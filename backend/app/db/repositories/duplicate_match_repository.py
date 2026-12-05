# DOCUFLOW AI - DUPLICATE MATCH REPOSITORY

from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import select, func, text, or_
from sqlalchemy.orm import Session, aliased

from ..document_model import Document
from ..duplicate_match_model import DuplicateMatchRecord
from ..document_fingerprint_model import DocumentFingerprintRecord
from ..user_model import User

from .fingerprint_repository import FingerprintRepository

from ...services.duplicate_detector import (
    DocumentFingerprint,
    DuplicateDetectionResult,
    DuplicateDetector,
    DuplicateMatchType
)


class DuplicateMatchRepositoryError(ValueError):
    """Raised when a duplicate match operation is invalid."""


# ==========================================
# 1. DUPLICATE MATCH REPOSITORY
# ==========================================

class DuplicateMatchRepository:

    def __init__(self, session: Session):

        self.session = session
        self.fingerprints = FingerprintRepository(session)

    @staticmethod
    def validate_user_id(user_id):

        if not isinstance(user_id, UUID):
            raise DuplicateMatchRepositoryError(
                "User ID must be a UUID."
            )

    @staticmethod
    def parse_document_id(value):

        try:
            document_id = UUID(value)

        except (ValueError, TypeError, AttributeError):
            raise DuplicateMatchRepositoryError(
                "Invalid document ID."
            ) from None

        if str(document_id) != value:
            raise DuplicateMatchRepositoryError(
                "Document ID must use canonical UUID format."
            )

        return document_id

    # ======================================
    # 2. SAVE DUPLICATE MATCHES
    # ======================================

    def save_matches(
        self,
        user_id: UUID,
        detection: DuplicateDetectionResult
    ) -> list[DuplicateMatchRecord]:

        self.validate_user_id(user_id)

        if not isinstance(detection, DuplicateDetectionResult):
            raise DuplicateMatchRepositoryError(
                "Invalid duplicate detection result."
            )

        # Revalidate the supplied detection result.

        try:
            detection = DuplicateDetectionResult.model_validate(
                detection.model_dump()
            )

        except ValidationError:
            raise DuplicateMatchRepositoryError(
                "Duplicate detection validation failed."
            ) from None

        candidate_id = self.parse_document_id(
            detection.document_id
        )

        # Candidate must have a stored fingerprint
        # belonging to the requesting account.

        candidate = self.fingerprints.get_fingerprint(
            user_id, candidate_id
        )

        if candidate is None:
            raise DuplicateMatchRepositoryError(
                "Candidate fingerprint not found in this account."
            )

        matched_fingerprints = []
        matched_ids = set()

        # Validate every match before inserting anything.

        for match in detection.matches:

            matched_id = self.parse_document_id(
                match.matched_document_id
            )

            if matched_id == candidate_id:
                raise DuplicateMatchRepositoryError(
                    "A document cannot match itself."
                )

            if matched_id in matched_ids:
                raise DuplicateMatchRepositoryError(
                    "Repeated matched document ID."
                )

            fingerprint = self.fingerprints.get_fingerprint(
                user_id, matched_id
            )

            if fingerprint is None:
                raise DuplicateMatchRepositoryError(
                    "Matched fingerprint not found in this account."
                )

            matched_ids.add(matched_id)
            matched_fingerprints.append(fingerprint)

        # Recompute the claimed matching evidence using
        # fingerprints retrieved from PostgreSQL.

        expected = DuplicateDetector().detect(
            candidate,
            matched_fingerprints
        )

        expected_matches = {
            match.matched_document_id: match
            for match in expected.matches
        }

        supplied_matches = {
            match.matched_document_id: match
            for match in detection.matches
        }

        if (
            expected_matches != supplied_matches
            or expected.strongest_match
            != detection.strongest_match
            or expected.duplicate_detected
            != detection.duplicate_detected
        ):

            raise DuplicateMatchRepositoryError(
                "Duplicate evidence does not match stored fingerprints."
            )

        # Check for existing relationships before writing.

        for matched_id in matched_ids:

            existing = self.session.get(
                DuplicateMatchRecord,
                (candidate_id, matched_id)
            )

            if existing is not None:
                raise DuplicateMatchRepositoryError(
                    "Duplicate relationship already exists."
                )

        records = []

        for match in expected.matches:

            matching_types = set(match.matching_types)

            record = DuplicateMatchRecord(
                candidate_document_id=candidate_id,

                matched_document_id=UUID(
                    match.matched_document_id
                ),

                strongest_match=match.strongest_match.value,

                matches_file=(
                    DuplicateMatchType.EXACT_FILE
                    in matching_types
                ),

                matches_text=(
                    DuplicateMatchType.NORMALIZED_TEXT
                    in matching_types
                ),

                matches_financial=(
                    DuplicateMatchType.FINANCIAL_IDENTITY
                    in matching_types
                )
            )

            records.append(record)

        if records:

            self.session.add_all(records)

            # Caller controls commit and rollback.

            self.session.flush()

        return records

    # ======================================
    # 3. RETRIEVE DUPLICATE RELATIONSHIPS
    # ======================================

    def list_matches(
        self,
        user_id: UUID,
        document_id: UUID,
        limit: int = 20,
        offset: int = 0
    ) -> list[DuplicateMatchRecord]:

        self.validate_user_id(user_id)

        if not isinstance(document_id, UUID):
            raise DuplicateMatchRepositoryError(
                "Document ID must be a UUID."
            )

        if type(limit) is not int or not 1 <= limit <= 100:
            raise DuplicateMatchRepositoryError(
                "Limit must be between 1 and 100."
            )

        if (
            type(offset) is not int
            or not 0 <= offset <= 2**63 - 1
        ):
            raise DuplicateMatchRepositoryError(
                "Invalid pagination offset."
            )

        # The same documents table participates twice.
        # Aliases allow independent ownership checks.

        candidate_document = aliased(Document)
        matched_document = aliased(Document)

        statement = (
            select(DuplicateMatchRecord)

            .join(
                candidate_document,
                candidate_document.id
                == DuplicateMatchRecord.candidate_document_id
            )

            .join(
                matched_document,
                matched_document.id
                == DuplicateMatchRecord.matched_document_id
            )

            .where(
                DuplicateMatchRecord.candidate_document_id
                == document_id,

                candidate_document.user_id == user_id,

                matched_document.user_id == user_id
            )

            .order_by(
                DuplicateMatchRecord.matched_document_id
            )

            .limit(limit)
            .offset(offset)
        )

        return list(
            self.session.scalars(statement).all()
        )


# ==========================================
# 4. LIVE DATABASE VERIFICATION
# ==========================================

def run_live_tests():

    import time

    from .document_repository import DocumentRepository

    from ...services.database_connection import (
        DatabaseConnection
    )

    print("=" * 65)
    print("DOCUFLOW AI - DUPLICATE MATCH REPOSITORY TEST")
    print("=" * 65)

    started = time.perf_counter()
    database = DatabaseConnection()

    user_a = uuid4()
    user_b = uuid4()

    document_ids = []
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

        except DuplicateMatchRepositoryError:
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
                        email=f"matches-{user_a.hex}@example.com"
                    ),
                    User(
                        id=user_b,
                        email=f"matches-{user_b.hex}@example.com"
                    )
                ])

                session.flush()

                documents = DocumentRepository(session)
                fingerprints = FingerprintRepository(session)

                repository = DuplicateMatchRepository(session)
                detector = DuplicateDetector()

                def create_fingerprint(
                    owner,
                    filename,
                    file_hash,
                    text_hash=None,
                    financial_hash=None
                ):

                    document = documents.create_document(
                        owner,
                        filename,
                        2048
                    )

                    document_ids.append(document.id)

                    fingerprint = DocumentFingerprint(
                        document_id=str(document.id),
                        scope_id=str(owner),
                        file_hash=file_hash,
                        text_hash=text_hash,
                        financial_fingerprint=financial_hash
                    )

                    fingerprints.save_fingerprint(
                        owner, fingerprint
                    )

                    return fingerprint

                exact = create_fingerprint(
                    user_a,
                    "exact.pdf",
                    "a" * 64
                )

                normalized = create_fingerprint(
                    user_a,
                    "normalized.pdf",
                    "d" * 64,
                    text_hash="b" * 64
                )

                financial = create_fingerprint(
                    user_a,
                    "financial.pdf",
                    "e" * 64,
                    financial_hash="c" * 64
                )

                candidate = create_fingerprint(
                    user_a,
                    "candidate.pdf",
                    "a" * 64,
                    text_hash="b" * 64,
                    financial_hash="c" * 64
                )

                foreign = create_fingerprint(
                    user_b,
                    "foreign.pdf",
                    "a" * 64
                )

                fresh = create_fingerprint(
                    user_a,
                    "fresh.pdf",
                    "a" * 64
                )

                unique = create_fingerprint(
                    user_a,
                    "unique.pdf",
                    "9" * 64
                )

                candidate_id = UUID(candidate.document_id)
                fresh_id = UUID(fresh.document_id)

                print("\n--- DUPLICATE MATCH STORAGE ---")

                detection = detector.detect(
                    candidate,
                    [exact, normalized, financial]
                )

                records = repository.save_matches(
                    user_a, detection
                )

                check(
                    "All three duplicate relationships stored",
                    len(records) == 3
                )

                session.expire_all()

                stored = repository.list_matches(
                    user_a, candidate_id
                )

                evidence = {
                    str(record.matched_document_id): (
                        record.strongest_match,
                        record.matches_file,
                        record.matches_text,
                        record.matches_financial
                    )
                    for record in stored
                }

                check(
                    "Duplicate matching evidence round trip",
                    evidence == {
                        exact.document_id: (
                            "exact_file", True, False, False
                        ),

                        normalized.document_id: (
                            "normalized_text", False, True, False
                        ),

                        financial.document_id: (
                            "financial_identity", False, False, True
                        )
                    }
                )

                print("\n--- ACCOUNT ISOLATION ---")

                check(
                    "Cross-account match retrieval blocked",
                    repository.list_matches(
                        user_b, candidate_id
                    ) == []
                )

                foreign_detection = detector.detect(
                    foreign, []
                )

                check(
                    "Cross-account candidate rejected",
                    rejected(
                        lambda: repository.save_matches(
                            user_a, foreign_detection
                        )
                    )
                )

                # Simulate a falsely claimed account scope.

                foreign_claim = foreign.model_copy(
                    update={"scope_id": str(user_a)}
                )

                invalid_batch = detector.detect(
                    fresh,
                    [exact, foreign_claim]
                )

                check(
                    "Cross-account match batch rejected completely",
                    rejected(
                        lambda: repository.save_matches(
                            user_a, invalid_batch
                        )
                    )
                    and repository.list_matches(
                        user_a, fresh_id
                    ) == []
                )

                print("\n--- EVIDENCE VALIDATION ---")

                check(
                    "Existing relationships cannot be overwritten",
                    rejected(
                        lambda: repository.save_matches(
                            user_a, detection
                        )
                    )
                )

                no_match = detector.detect(
                    unique,
                    [exact, normalized, financial]
                )

                check(
                    "No-match result creates no relationships",
                    repository.save_matches(
                        user_a, no_match
                    ) == []
                )

                real_detection = detector.detect(
                    fresh, [exact]
                )

                false_match = real_detection.matches[0].model_copy(
                    update={
                        "strongest_match":
                            DuplicateMatchType.NORMALIZED_TEXT,

                        "matching_types": [
                            DuplicateMatchType.NORMALIZED_TEXT
                        ]
                    }
                )

                forged_detection = real_detection.model_copy(
                    update={
                        "strongest_match":
                            DuplicateMatchType.NORMALIZED_TEXT,

                        "matches": [false_match]
                    }
                )

                check(
                    "Forged matching evidence rejected",
                    rejected(
                        lambda: repository.save_matches(
                            user_a, forged_detection
                        )
                    )
                )

                self_match = real_detection.matches[0].model_copy(
                    update={
                        "matched_document_id": fresh.document_id
                    }
                )

                self_detection = real_detection.model_copy(
                    update={"matches": [self_match]}
                )

                check(
                    "Self duplicate relationship rejected",
                    rejected(
                        lambda: repository.save_matches(
                            user_a, self_detection
                        )
                    )
                )

                check(
                    "Invalid identifiers and pagination rejected",
                    all([
                        rejected(
                            lambda: repository.list_matches(
                                "invalid-user", candidate_id
                            )
                        ),

                        rejected(
                            lambda: repository.list_matches(
                                user_a, candidate_id, limit=101
                            )
                        ),

                        rejected(
                            lambda: repository.list_matches(
                                user_a, candidate_id, offset=-1
                            )
                        )
                    ])
                )

                print("\n--- DEFENSIVE READ VERIFICATION ---")

                # Deliberately bypass the repository to simulate
                # an inconsistent cross-account database record.

                session.add(
                    DuplicateMatchRecord(
                        candidate_document_id=candidate_id,
                        matched_document_id=UUID(
                            foreign.document_id
                        ),
                        strongest_match="exact_file",
                        matches_file=True,
                        matches_text=False,
                        matches_financial=False
                    )
                )

                session.flush()

                visible = repository.list_matches(
                    user_a, candidate_id
                )

                check(
                    "Inconsistent cross-account records hidden",
                    len(visible) == 3
                    and all(
                        str(record.matched_document_id)
                        != foreign.document_id
                        for record in visible
                    )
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
                .where(Document.id.in_(document_ids))
            )

            remaining_fingerprints = session.scalar(
                select(func.count())
                .select_from(DocumentFingerprintRecord)
                .where(
                    DocumentFingerprintRecord.document_id
                    .in_(document_ids)
                )
            )

            remaining_matches = session.scalar(
                select(func.count())
                .select_from(DuplicateMatchRecord)
                .where(
                    or_(
                        DuplicateMatchRecord.candidate_document_id
                        .in_(document_ids),

                        DuplicateMatchRecord.matched_document_id
                        .in_(document_ids)
                    )
                )
            )

            print("Remaining users:", remaining_users)
            print("Remaining documents:", remaining_documents)
            print("Remaining fingerprints:", remaining_fingerprints)
            print("Remaining duplicate matches:", remaining_matches)

            check(
                "Complete test transaction rollback",
                remaining_users == 0
                and remaining_documents == 0
                and remaining_fingerprints == 0
                and remaining_matches == 0
            )

    finally:

        database.dispose()
        print("Database Engine Disposed: YES")

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL DUPLICATE MATCH REPOSITORY TEST SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {len(checks)}/12")
    print(f"Checks Failed: {12 - len(checks)}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if len(checks) != 12:
        raise SystemExit(1)

    print("Duplicate Match Repository Verification: PASSED")
    print("ALL 12 DUPLICATE MATCH CHECKS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    run_live_tests()