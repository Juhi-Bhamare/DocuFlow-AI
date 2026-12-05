# DOCUFLOW AI - DATABASE-BACKED DOCUMENT PROCESSOR

from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select, delete, func, text

from ..db.model_registry import User, Document

from ..db.repositories.document_repository import (
    DocumentRepository
)

from ..db.repositories.fingerprint_repository import (
    FingerprintRepository
)

from ..db.repositories.financial_repository import (
    FinancialRepository
)

from ..db.repositories.document_review_repository import (
    DocumentReviewRepository
)

from ..db.repositories.processing_history_repository import (
    ProcessingHistoryRepository
)

from ..db.repositories.duplicate_match_repository import (
    DuplicateMatchRepository
)

from .database_connection import DatabaseConnection

from .file_hasher import FileHasher

from .duplicate_detector import (
    DocumentFingerprint,
    DuplicateMatchType
)

from .duplicate_aware_pipeline import (
    DuplicateAwarePipeline,
    DuplicateAwareProcessingResult
)

from .document_persistence import (
    DocumentPersistenceService,
    PersistencePayload,
    PersistenceResult
)


class DatabaseDocumentProcessingError(ValueError):
    """Raised when a document cannot be processed safely."""


# ==========================================
# 1. DATABASE-BACKED DOCUMENT PROCESSOR
# ==========================================

class DatabaseDocumentProcessor:

    def __init__(
        self,
        database: DatabaseConnection,
        pipeline: DuplicateAwarePipeline | None = None
    ):

        self.database = database

        self.pipeline = (
            pipeline
            if pipeline is not None
            else DuplicateAwarePipeline()
        )

        self.file_hasher = FileHasher()

    # ======================================
    # 2. CONVERT AI RESULTS FOR PERSISTENCE
    # ======================================

    @staticmethod
    def build_payload(
        result: DuplicateAwareProcessingResult
    ) -> PersistencePayload:

        duration_ms = round(
            result.total_processing_time_seconds * 1000
        )

        # Exact duplicates can skip AI processing.

        if result.processing_skipped:

            if result.processing_result is not None:
                raise DatabaseDocumentProcessingError(
                    "Unexpected processing data for skipped document."
                )

            return PersistencePayload(
                fingerprint=result.fingerprint,
                route=None,
                duration_ms=duration_ms
            )

        routing = result.processing_result

        if routing is None:
            raise DatabaseDocumentProcessingError(
                "Document processing result is missing."
            )

        route = routing.route.value

        financial_data = None

        if route == "invoice":

            if routing.invoice_result is None:
                raise DatabaseDocumentProcessingError(
                    "Invoice extraction result is missing."
                )

            financial_data = routing.invoice_result.invoice

        elif route == "receipt":

            if routing.receipt_result is None:
                raise DatabaseDocumentProcessingError(
                    "Receipt extraction result is missing."
                )

            financial_data = routing.receipt_result.receipt

        # Preserve the original AI processing warnings.
        # Duplicate warnings will be recalculated using
        # the latest database information.

        return PersistencePayload(
            fingerprint=result.fingerprint,

            route=route,

            document_type=(
                routing.classification.document_type.value
            ),

            page_count=routing.document.page_count,

            extraction_method=(
                routing.document.extraction_method.value
            ),

            extracted_text=routing.document.full_text,

            financial_data=financial_data,

            requires_review=routing.requires_review,

            review_reasons=list(routing.review_reasons),

            duration_ms=duration_ms
        )

    # ======================================
    # 3. PROCESS A REGISTERED DOCUMENT
    # ======================================

    def process(
        self,
        user_id: UUID,
        document_id: UUID,
        file_path: str | Path,
        language: str = "eng"
    ) -> PersistenceResult:

        if not isinstance(user_id, UUID):
            raise DatabaseDocumentProcessingError(
                "User ID must be a UUID."
            )

        if not isinstance(document_id, UUID):
            raise DatabaseDocumentProcessingError(
                "Document ID must be a UUID."
            )

        # PHASE A: Verify document ownership.

        with self.database.session_factory() as session:

            documents = DocumentRepository(session)

            document = documents.get_document(
                user_id, document_id
            )

            if document is None:
                raise DatabaseDocumentProcessingError(
                    "Document not found in this account."
                )

            if document.status != "uploaded":
                raise DatabaseDocumentProcessingError(
                    "Document is not awaiting processing."
                )

            expected_size = document.file_size_bytes

        # The first database session is now closed.

        path = Path(file_path)

        if not path.is_file() or path.suffix.lower() != ".pdf":
            raise DatabaseDocumentProcessingError(
                "A valid PDF file is required."
            )

        if path.stat().st_size != expected_size:
            raise DatabaseDocumentProcessingError(
                "File size does not match registered metadata."
            )

        initial_hash = self.file_hasher.calculate_hash(path)

        initial_fingerprint = DocumentFingerprint(
            document_id=str(document_id),
            scope_id=str(user_id),
            file_hash=initial_hash
        )

        # PHASE B: Look for exact file duplicates.

        with self.database.session_factory() as session:

            fingerprints = FingerprintRepository(session)

            candidates = fingerprints.find_candidates(
                user_id,
                initial_fingerprint
            )

        # Close the database session before AI inference.

        # PHASE C: Run the existing processing pipeline.

        processing_result = self.pipeline.process(
            file_path=path,
            document_id=str(document_id),
            scope_id=str(user_id),
            existing_documents=candidates,
            language=language
        )

        # Detect changes to the source file during processing.

        final_hash = self.file_hasher.calculate_hash(path)

        if (
            processing_result.fingerprint.file_hash
            != initial_hash
            or final_hash != initial_hash
            or path.stat().st_size != expected_size
        ):

            raise DatabaseDocumentProcessingError(
                "Source file changed during processing."
            )

        payload = self.build_payload(processing_result)

        # PHASE D: Persist results in a short transaction.
        # The persistence service performs a fresh,
        # account-locked duplicate search.

        with self.database.transaction() as session:

            persistence = DocumentPersistenceService(
                session
            )

            result = persistence.persist(
                user_id,
                payload
            )

        # The transaction has committed successfully.

        return result


# ==========================================
# 4. LIVE AI AND DATABASE INTEGRATION TEST
# ==========================================

def run_live_tests():

    import time
    from decimal import Decimal

    print("=" * 65)
    print("DOCUFLOW AI - DATABASE DOCUMENT PROCESSOR TEST")
    print("=" * 65)

    started = time.perf_counter()

    project_root = Path(__file__).resolve().parents[3]

    invoice_path = (
        project_root
        / "tests"
        / "fixtures"
        / "invoices"
        / "balanced_invoice.pdf"
    )

    if not invoice_path.is_file():
        raise RuntimeError(
            "Required invoice fixture is missing."
        )

    database = DatabaseConnection()

    user_a = uuid4()
    user_b = uuid4()

    test_users = [user_a, user_b]

    checks = []

    cleanup_needed = False

    def check(name, condition):

        if not condition:
            print(f"{name}: FAILED")
            raise AssertionError(name)

        checks.append(name)

        print(f"{name}: PASSED")

    def rejected(operation):

        try:
            operation()

        except DatabaseDocumentProcessingError:
            return True

        return False

    try:

        # Create temporary synthetic accounts and documents.
        # Commit them so separate sessions can access them.

        with database.transaction() as session:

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

            revision = session.execute(text("""
                SELECT version_num
                FROM docuflow.alembic_version
            """)).scalar_one()

            if revision != "3a63078b09d2":
                raise RuntimeError(
                    "Unexpected migration revision."
                )

            print("Database Identity: VERIFIED")

            cleanup_needed = True

            session.add_all([
                User(
                    id=user_a,
                    email=f"processor-{user_a.hex}@example.com"
                ),
                User(
                    id=user_b,
                    email=f"processor-{user_b.hex}@example.com"
                )
            ])

            session.flush()

            documents = DocumentRepository(session)

            file_size = invoice_path.stat().st_size

            original_id = documents.create_document(
                user_a,
                "balanced_invoice.pdf",
                file_size
            ).id

            duplicate_id = documents.create_document(
                user_a,
                "duplicate_invoice.pdf",
                file_size
            ).id

            foreign_id = documents.create_document(
                user_b,
                "balanced_invoice.pdf",
                file_size
            ).id

            invalid_size_id = documents.create_document(
                user_a,
                "invalid_size.pdf",
                file_size + 1
            ).id

        processor = DatabaseDocumentProcessor(database)

        print("\n--- DEFENSIVE VALIDATION ---")

        check(
            "Unauthorized document processing blocked",
            rejected(
                lambda: processor.process(
                    user_b,
                    original_id,
                    invoice_path
                )
            )
        )

        check(
            "Mismatched file size rejected",
            rejected(
                lambda: processor.process(
                    user_a,
                    invalid_size_id,
                    invoice_path
                )
            )
        )

        print("\n--- REAL AI INVOICE PROCESSING ---")

        first_started = time.perf_counter()

        original = processor.process(
            user_a,
            original_id,
            invoice_path
        )

        first_elapsed = time.perf_counter() - first_started

        check(
            "Real PDF processed successfully",
            original.status == "processed"
            and not original.processing_skipped
            and not original.duplicate_detection
            .duplicate_detected
        )

        print(
            "Original processing time:",
            f"{first_elapsed:.3f} seconds"
        )

        print("\n--- COMMITTED PERSISTENCE ---")

        # Read committed results using another session.

        with database.session_factory() as session:

            financial = FinancialRepository(session)

            fingerprints = FingerprintRepository(session)

            reviews = DocumentReviewRepository(session)

            invoice = financial.get_financial_record(
                user_a,
                original_id
            )

            check(
                "Extracted invoice committed to PostgreSQL",
                invoice is not None
                and invoice.invoice_number == "INV-PDF-001"
                and invoice.currency == "INR"
                and invoice.total == Decimal("11800")
            )

            fingerprint = fingerprints.get_fingerprint(
                user_a,
                original_id
            )

            expected_hash = FileHasher().calculate_hash(
                invoice_path
            )

            check(
                "Real document fingerprints committed",
                fingerprint is not None
                and fingerprint.file_hash == expected_hash
                and fingerprint.text_hash is not None
                and fingerprint.financial_fingerprint
                is not None
            )

            review = reviews.get_review(
                user_a,
                original_id
            )

            check(
                "Human approval remains pending",
                review is not None
                and review.status == "pending"
                and review.block_automatic_registration
            )

        print("\n--- REAL EXACT DUPLICATE DETECTION ---")

        duplicate_started = time.perf_counter()

        duplicate = processor.process(
            user_a,
            duplicate_id,
            invoice_path
        )

        duplicate_elapsed = (
            time.perf_counter() - duplicate_started
        )

        check(
            "Exact duplicate skips AI processing",
            duplicate.processing_skipped
            and duplicate.status == "review_required"
            and duplicate.duplicate_detection.strongest_match
            == DuplicateMatchType.EXACT_FILE
        )

        print(
            "Duplicate processing time:",
            f"{duplicate_elapsed:.3f} seconds"
        )

        with database.session_factory() as session:

            matches = DuplicateMatchRepository(session)
            history = ProcessingHistoryRepository(session)
            financial = FinancialRepository(session)

            saved_matches = matches.list_matches(
                user_a,
                duplicate_id
            )

            saved_history = history.list_history(
                user_a,
                duplicate_id
            )

            check(
                "Duplicate evidence and history committed",
                len(saved_matches) == 1
                and saved_matches[0].matched_document_id
                == original_id
                and saved_matches[0].matches_file
                and len(saved_history) == 1
                and saved_history[0].outcome == "skipped"
                and financial.get_financial_record(
                    user_a,
                    duplicate_id
                ) is None
            )

        print("\n--- CROSS-ACCOUNT PROCESSING ---")

        foreign = processor.process(
            user_b,
            foreign_id,
            invoice_path
        )

        check(
            "Identical PDF in another account is independent",
            not foreign.processing_skipped
            and not foreign.duplicate_detection
            .duplicate_detected
            and foreign.status == "processed"
        )

    finally:

        # Unlike earlier rollback-only tests, this test
        # commits records to verify real persistence.
        # Delete only our uniquely identified test accounts.

        try:

            if cleanup_needed:

                print("\n--- SYNTHETIC RECORD CLEANUP ---")

                with database.transaction() as session:

                    session.execute(
                        delete(Document).where(
                            Document.user_id.in_(test_users)
                        )
                    )

                    session.execute(
                        delete(User).where(
                            User.id.in_(test_users)
                        )
                    )

                # Dependent records are removed by
                # PostgreSQL's cascading foreign keys.

                with database.session_factory() as session:

                    remaining_users = session.scalar(
                        select(func.count())
                        .select_from(User)
                        .where(User.id.in_(test_users))
                    )

                    remaining_documents = session.scalar(
                        select(func.count())
                        .select_from(Document)
                        .where(
                            Document.user_id.in_(test_users)
                        )
                    )

                    print(
                        "Remaining synthetic users:",
                        remaining_users
                    )

                    print(
                        "Remaining synthetic documents:",
                        remaining_documents
                    )

                    check(
                        "Committed test records cleaned up",
                        remaining_users == 0
                        and remaining_documents == 0
                    )

        finally:

            database.dispose()

            print("Database Engine Disposed: YES")

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL DATABASE PROCESSOR TEST SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {len(checks)}/10")
    print(f"Checks Failed: {10 - len(checks)}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if len(checks) != 10:
        raise SystemExit(1)

    print("Database Document Processor Verification: PASSED")
    print("ALL 10 INTEGRATION CHECKS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    run_live_tests()