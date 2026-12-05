# DOCUFLOW AI - UNIFIED DOCUMENT PERSISTENCE

from typing import Literal
from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator
)

from sqlalchemy import select, text, func
from sqlalchemy.orm import Session

from ..db.model_registry import User, Document

from ..db.repositories.fingerprint_repository import (
    FingerprintRepository
)

from ..db.repositories.financial_repository import (
    FinancialRepository
)

from ..db.repositories.processing_history_repository import (
    ProcessingHistoryRepository
)

from ..db.repositories.document_review_repository import (
    DocumentReviewRepository
)

from ..db.repositories.duplicate_match_repository import (
    DuplicateMatchRepository
)

from ..schemas.invoice import InvoiceData
from ..schemas.receipt import ReceiptData

from .duplicate_detector import (
    DocumentFingerprint,
    DuplicateDetector,
    DuplicateDetectionResult,
    DuplicateMatchType
)

from .duplicate_review_policy import DuplicateReviewPolicy


class DocumentPersistenceError(ValueError):
    """Raised when a persistence operation is invalid."""


# ==========================================
# 1. PERSISTENCE INPUT SCHEMA
# ==========================================

class PersistencePayload(BaseModel):

    model_config = ConfigDict(extra="forbid")

    fingerprint: DocumentFingerprint

    route: Literal[
        "invoice",
        "receipt",
        "unsupported",
        "manual_review"
    ] | None

    document_type: Literal[
        "invoice",
        "receipt",
        "other",
        "unknown"
    ] = "unknown"

    page_count: int | None = Field(
        default=None,
        ge=1,
        le=20,
        strict=True
    )

    extraction_method: Literal[
        "digital_text",
        "ocr",
        "hybrid"
    ] | None = None

    extracted_text: str | None = None

    financial_data: InvoiceData | ReceiptData | None = None

    requires_review: bool = False

    review_reasons: list[str] = Field(
        default_factory=list
    )

    duration_ms: int = Field(
        ge=0,
        le=2**63 - 1,
        strict=True
    )

    @model_validator(mode="after")
    def validate_processing_result(self):

        # No route means processing was skipped
        # because an exact file duplicate was detected.

        if self.route is None:

            if (
                self.document_type != "unknown"
                or self.page_count is not None
                or self.extraction_method is not None
                or self.extracted_text is not None
                or self.financial_data is not None
                or self.fingerprint.text_hash is not None
                or self.fingerprint.financial_fingerprint
                is not None
            ):
                raise ValueError(
                    "Skipped processing must contain file-only evidence."
                )

            return self

        # Completed processing requires extraction information.

        if (
            self.page_count is None
            or self.extraction_method is None
            or not self.extracted_text
            or not self.extracted_text.strip()
            or "\x00" in self.extracted_text
        ):
            raise ValueError(
                "Completed processing requires extracted document data."
            )

        if self.route == "invoice":

            if (
                self.document_type != "invoice"
                or not isinstance(
                    self.financial_data, InvoiceData
                )
            ):
                raise ValueError("Invalid invoice result.")

        elif self.route == "receipt":

            if (
                self.document_type != "receipt"
                or not isinstance(
                    self.financial_data, ReceiptData
                )
            ):
                raise ValueError("Invalid receipt result.")

        elif self.financial_data is not None:

            raise ValueError(
                "This processing route cannot contain financial data."
            )

        return self


# ==========================================
# 2. PERSISTENCE OUTPUT SCHEMA
# ==========================================

class PersistenceResult(BaseModel):

    document_id: UUID
    status: str
    duplicate_detection: DuplicateDetectionResult
    processing_skipped: bool
    requires_review: bool
    block_automatic_registration: bool
    review_reasons: list[str]


# ==========================================
# 3. UNIFIED PERSISTENCE SERVICE
# ==========================================

class DocumentPersistenceService:

    def __init__(self, session: Session):

        self.session = session

        self.fingerprints = FingerprintRepository(session)
        self.financial = FinancialRepository(session)
        self.history = ProcessingHistoryRepository(session)
        self.reviews = DocumentReviewRepository(session)
        self.matches = DuplicateMatchRepository(session)

    def lock_account(self, user_id: UUID):

        # Fresh duplicate searches require READ COMMITTED.

        isolation = self.session.execute(
            text("SHOW transaction_isolation")
        ).scalar_one()

        if isolation != "read committed":
            raise DocumentPersistenceError(
                "Unexpected transaction isolation level."
            )

        # Serialize cooperating persistence operations
        # belonging to the same account.

        account = self.session.execute(
            text("""
                SELECT id
                FROM docuflow.users
                WHERE id = :user_id
                FOR NO KEY UPDATE
            """),
            {"user_id": user_id}
        ).scalar_one_or_none()

        if account is None:
            raise DocumentPersistenceError(
                "Account not found."
            )

    def persist(
        self,
        user_id: UUID,
        payload: PersistencePayload
    ) -> PersistenceResult:

        if not isinstance(user_id, UUID):
            raise DocumentPersistenceError(
                "User ID must be a UUID."
            )

        if not isinstance(payload, PersistencePayload):
            raise DocumentPersistenceError(
                "Invalid persistence payload."
            )

        # Revalidate incoming data before database writes.

        try:

            payload = PersistencePayload.model_validate(
                payload.model_dump()
            )

            document_id = UUID(
                payload.fingerprint.document_id
            )

        except (ValidationError, ValueError, TypeError):

            raise DocumentPersistenceError(
                "Persistence payload validation failed."
            ) from None

        if (
            payload.fingerprint.scope_id != str(user_id)
            or payload.fingerprint.document_id
            != str(document_id)
        ):
            raise DocumentPersistenceError(
                "Invalid document identity or account scope."
            )

        # SAVEPOINT protects this coordinated operation.
        # The caller still owns the outer transaction.

        with self.session.begin_nested():

            self.lock_account(user_id)

            document = self.session.scalars(
                select(Document)
                .where(
                    Document.id == document_id,
                    Document.user_id == user_id
                )
                .execution_options(populate_existing=True)
            ).one_or_none()

            if document is None:
                raise DocumentPersistenceError(
                    "Document not found in this account."
                )

            if document.status != "uploaded":
                raise DocumentPersistenceError(
                    "Document is not awaiting processing."
                )

            # Search current database fingerprints.

            candidates = self.fingerprints.find_candidates(
                user_id,
                payload.fingerprint
            )

            detection = DuplicateDetector().detect(
                payload.fingerprint,
                candidates
            )

            duplicate_review = (
                DuplicateReviewPolicy().evaluate(detection)
            )

            skipped = payload.route is None

            # Never skip processing without confirmed
            # exact-file duplicate evidence.

            if skipped and (
                detection.strongest_match
                != DuplicateMatchType.EXACT_FILE
            ):
                raise DocumentPersistenceError(
                    "Exact duplicate evidence is required to skip."
                )

            reasons = list(payload.review_reasons)

            reasons.extend(
                f"Duplicate: {reason}"
                for reason in duplicate_review.review_reasons
            )

            if payload.route == "unsupported":
                reasons.append("Unsupported document type.")

            elif payload.route == "manual_review":
                reasons.append("Manual document review required.")

            reasons = list(dict.fromkeys(reasons))

            requires_review = (
                payload.requires_review
                or duplicate_review.requires_review
                or bool(reasons)
            )

            # Determine the final document status.

            if payload.route == "unsupported":

                status = "unsupported"

            elif requires_review:

                status = "review_required"

            else:

                status = "processed"

            # Update document metadata.

            document.document_type = payload.document_type
            document.page_count = payload.page_count
            document.extraction_method = (
                payload.extraction_method
            )
            document.extracted_text = payload.extracted_text
            document.status = status
            document.requires_review = requires_review

            self.session.flush()

            # Save fingerprints before duplicate relationships.

            self.fingerprints.save_fingerprint(
                user_id,
                payload.fingerprint
            )

            if payload.financial_data is not None:

                self.financial.save_financial_record(
                    user_id,
                    document_id,
                    payload.financial_data
                )

            # Every document starts with pending human review.

            self.reviews.create_pending_review(
                user_id,
                document_id,
                reasons
            )

            self.matches.save_matches(
                user_id,
                detection
            )

            # Record history only after the previous
            # persistence operations have succeeded.

            self.history.record_attempt(
                user_id=user_id,
                document_id=document_id,
                outcome="skipped" if skipped else "completed",
                route=payload.route,
                duration_ms=payload.duration_ms,
                details={
                    "processing_skipped": skipped,
                    "requires_review": requires_review,
                    "duplicate_detected":
                        detection.duplicate_detected
                }
            )

            return PersistenceResult(
                document_id=document_id,
                status=status,
                duplicate_detection=detection,
                processing_skipped=skipped,
                requires_review=requires_review,
                block_automatic_registration=True,
                review_reasons=reasons
            )


# ==========================================
# 4. LIVE INTEGRATION TESTS
# ==========================================

def run_live_tests():

    import time

    from datetime import date
    from decimal import Decimal
    from unittest.mock import patch

    from ..db.repositories.document_repository import (
        DocumentRepository
    )

    from .database_connection import DatabaseConnection

    print("=" * 65)
    print("DOCUFLOW AI - UNIFIED PERSISTENCE TEST")
    print("=" * 65)

    started = time.perf_counter()

    database = DatabaseConnection()

    user_a = uuid4()
    user_b = uuid4()

    checks = []

    def check(name, condition):

        if not condition:
            print(f"{name}: FAILED")
            raise AssertionError(name)

        checks.append(name)
        print(f"{name}: PASSED")

    def rejected(operation):

        try:
            operation()

        except DocumentPersistenceError:
            return True

        return False

    try:

        with database.session_factory() as session:

            try:

                identity = session.execute(text("""
                    SELECT
                        current_database(),
                        current_user,
                        current_schema()
                """)).one()

                if tuple(identity) != (
                    "docuflow_ai",
                    "docuflow_app",
                    "docuflow"
                ):
                    raise RuntimeError(
                        "Unexpected database identity."
                    )

                print("Database Identity: VERIFIED")

                session.add_all([
                    User(
                        id=user_a,
                        email=f"persist-{user_a.hex}@example.com"
                    ),
                    User(
                        id=user_b,
                        email=f"persist-{user_b.hex}@example.com"
                    )
                ])

                session.flush()

                documents = DocumentRepository(session)

                service = DocumentPersistenceService(session)

                invoice = InvoiceData(
                    invoice_number="PERSIST-001",
                    vendor_name="Synthetic Technologies",
                    invoice_date=date(2026, 12, 5),
                    currency="INR",
                    subtotal=Decimal("10000"),
                    tax=Decimal("1800"),
                    total=Decimal("11800")
                )

                def create_payload(
                    owner,
                    file_hash,
                    route="invoice",
                    text_hash=None,
                    financial_hash=None
                ):

                    document = documents.create_document(
                        owner,
                        "persistence_test.pdf",
                        2048
                    )

                    fingerprint = DocumentFingerprint(
                        document_id=str(document.id),
                        scope_id=str(owner),
                        file_hash=file_hash,
                        text_hash=text_hash,
                        financial_fingerprint=financial_hash
                    )

                    if route is None:

                        return PersistencePayload(
                            fingerprint=fingerprint,
                            route=None,
                            duration_ms=1
                        )

                    return PersistencePayload(
                        fingerprint=fingerprint,
                        route=route,
                        document_type=(
                            "invoice"
                            if route == "invoice"
                            else "other"
                            if route == "unsupported"
                            else "unknown"
                        ),
                        page_count=1,
                        extraction_method="digital_text",
                        extracted_text="Synthetic document",
                        financial_data=(
                            invoice
                            if route == "invoice"
                            else None
                        ),
                        duration_ms=2000
                    )

                print("\n--- SUCCESSFUL PERSISTENCE ---")

                original = create_payload(
                    user_a,
                    "a" * 64,
                    text_hash="b" * 64,
                    financial_hash="c" * 64
                )

                result = service.persist(user_a, original)

                original_id = result.document_id

                check(
                    "Complete invoice persistence",
                    result.status == "processed"
                    and not result.requires_review
                    and service.financial.get_financial_record(
                        user_a, original_id
                    ) == invoice
                    and service.fingerprints.get_fingerprint(
                        user_a, original_id
                    ) == original.fingerprint
                    and len(service.history.list_history(
                        user_a, original_id
                    )) == 1
                )

                check(
                    "Clean invoice remains pending approval",
                    service.reviews.get_review(
                        user_a, original_id
                    ).status == "pending"
                    and result.block_automatic_registration
                )

                print("\n--- DUPLICATE PERSISTENCE ---")

                exact = create_payload(
                    user_a,
                    "a" * 64,
                    route=None
                )

                exact_result = service.persist(
                    user_a, exact
                )

                exact_id = exact_result.document_id

                check(
                    "Exact duplicate safely skipped",
                    exact_result.processing_skipped
                    and exact_result.status == "review_required"
                    and exact_result.requires_review
                    and service.financial.get_financial_record(
                        user_a, exact_id
                    ) is None
                    and service.history.list_history(
                        user_a, exact_id
                    )[0].outcome == "skipped"
                )

                duplicate_rows = service.matches.list_matches(
                    user_a, exact_id
                )

                check(
                    "Exact duplicate relationship persisted",
                    len(duplicate_rows) == 1
                    and duplicate_rows[0].matched_document_id
                    == original_id
                )

                reformatted = create_payload(
                    user_a,
                    "d" * 64,
                    text_hash="b" * 64,
                    financial_hash="c" * 64
                )

                reformatted_result = service.persist(
                    user_a, reformatted
                )

                check(
                    "Fresh database duplicate search",
                    reformatted_result.status
                    == "review_required"
                    and reformatted_result.duplicate_detection
                    .strongest_match
                    == DuplicateMatchType.NORMALIZED_TEXT
                    and not reformatted_result.processing_skipped
                )

                print("\n--- OTHER PROCESSING ROUTES ---")

                unsupported = create_payload(
                    user_a,
                    "e" * 64,
                    route="unsupported"
                )

                unsupported_result = service.persist(
                    user_a, unsupported
                )

                check(
                    "Unsupported document persisted safely",
                    unsupported_result.status == "unsupported"
                    and unsupported_result.requires_review
                    and unsupported_result
                    .block_automatic_registration
                )

                manual = create_payload(
                    user_a,
                    "f" * 64,
                    route="manual_review"
                )

                manual_result = service.persist(
                    user_a, manual
                )

                check(
                    "Manual review route persisted safely",
                    manual_result.status == "review_required"
                    and manual_result.requires_review
                )

                print("\n--- DEFENSIVE VALIDATION ---")

                check(
                    "Cross-account persistence rejected",
                    rejected(
                        lambda: service.persist(
                            user_b, original
                        )
                    )
                )

                invalid_skip = create_payload(
                    user_a,
                    "0" * 64,
                    route=None
                )

                check(
                    "Unsupported skip request rejected",
                    rejected(
                        lambda: service.persist(
                            user_a, invalid_skip
                        )
                    )
                )

                check(
                    "Repeated persistence rejected",
                    rejected(
                        lambda: service.persist(
                            user_a, original
                        )
                    )
                )

                print("\n--- ATOMIC ROLLBACK TEST ---")

                failing = create_payload(
                    user_a,
                    "1" * 64,
                    text_hash="b" * 64,
                    financial_hash="c" * 64
                )

                failing_id = UUID(
                    failing.fingerprint.document_id
                )

                # Simulate failure during the final write.
                # Earlier writes must also be rolled back.

                simulated_failure = False

                with patch.object(
                    ProcessingHistoryRepository,
                    "record_attempt",
                    side_effect=RuntimeError(
                        "SIMULATED_PERSISTENCE_FAILURE"
                    )
                ):

                    try:
                        service.persist(user_a, failing)

                    except RuntimeError as exc:

                        simulated_failure = (
                            str(exc)
                            == "SIMULATED_PERSISTENCE_FAILURE"
                        )

                session.expire_all()

                failed_document = documents.get_document(
                    user_a, failing_id
                )

                check(
                    "All partial processing writes rolled back",
                    simulated_failure
                    and failed_document.status == "uploaded"
                    and failed_document.extracted_text is None
                    and service.fingerprints.get_fingerprint(
                        user_a, failing_id
                    ) is None
                    and service.financial.get_financial_record(
                        user_a, failing_id
                    ) is None
                    and service.reviews.get_review(
                        user_a, failing_id
                    ) is None
                    and service.matches.list_matches(
                        user_a, failing_id
                    ) == []
                    and service.history.list_history(
                        user_a, failing_id
                    ) == []
                )

            finally:

                session.rollback()

                print("\nTest Transaction: ROLLED BACK")

        print("\n--- CLEANUP VERIFICATION ---")

        with database.session_factory() as session:

            remaining_users = session.scalar(
                select(func.count())
                .select_from(User)
                .where(User.id.in_([user_a, user_b]))
            )

            remaining_documents = session.scalar(
                select(func.count())
                .select_from(Document)
                .where(
                    Document.user_id.in_([user_a, user_b])
                )
            )

            print("Remaining users:", remaining_users)
            print("Remaining documents:", remaining_documents)

            check(
                "Complete test transaction rollback",
                remaining_users == 0
                and remaining_documents == 0
            )

    finally:

        database.dispose()

        print("Database Engine Disposed: YES")

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL UNIFIED PERSISTENCE TEST SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {len(checks)}/12")
    print(f"Checks Failed: {12 - len(checks)}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if len(checks) != 12:
        raise SystemExit(1)

    print("Unified Persistence Verification: PASSED")
    print("ALL 12 UNIFIED PERSISTENCE CHECKS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    run_live_tests()