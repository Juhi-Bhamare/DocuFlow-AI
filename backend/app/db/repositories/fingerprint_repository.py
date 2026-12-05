# DOCUFLOW AI - FINGERPRINT REPOSITORY

from uuid import UUID, uuid4

from sqlalchemy import select, and_, or_, func, text
from sqlalchemy.orm import Session

from ..document_model import Document
from ..document_fingerprint_model import DocumentFingerprintRecord
from ..user_model import User

from ...services.duplicate_detector import (
    DocumentFingerprint,
    DuplicateDetector
)


class FingerprintRepositoryError(ValueError):
    """Raised when fingerprint repository input is invalid."""


# ==========================================
# 1. FINGERPRINT REPOSITORY
# ==========================================

class FingerprintRepository:

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def validate_uuid(value, field_name):

        if not isinstance(value, UUID):
            raise FingerprintRepositoryError(
                f"{field_name} must be a UUID."
            )

    def validate_scope(self, user_id, fingerprint):

        self.validate_uuid(user_id, "user_id")

        if not isinstance(fingerprint, DocumentFingerprint):
            raise FingerprintRepositoryError(
                "Invalid fingerprint object."
            )

        if fingerprint.scope_id != str(user_id):
            raise FingerprintRepositoryError(
                "Fingerprint scope does not match the account."
            )

        try:
            document_id = UUID(fingerprint.document_id)

        except (ValueError, TypeError):
            raise FingerprintRepositoryError(
                "Invalid fingerprint document ID."
            ) from None

        if str(document_id) != fingerprint.document_id:
            raise FingerprintRepositoryError(
                "Document ID must use canonical UUID format."
            )

        return document_id

    @staticmethod
    def to_fingerprint(record, user_id):

        # Convert a database record into the existing
        # duplicate detection fingerprint object.

        return DocumentFingerprint(
            document_id=str(record.document_id),
            scope_id=str(user_id),
            file_hash=record.file_hash,
            text_hash=record.text_hash,
            financial_fingerprint=record.financial_fingerprint,
            text_normalization_version=(
                record.text_normalization_version
            ),
            financial_identity_version=(
                record.financial_identity_version
            )
        )

    # ======================================
    # 2. SAVE FINGERPRINT
    # ======================================

    def save_fingerprint(
        self,
        user_id: UUID,
        fingerprint: DocumentFingerprint
    ) -> DocumentFingerprintRecord:

        document_id = self.validate_scope(
            user_id, fingerprint
        )

        # Verify that the account owns the document.

        owned_document = self.session.scalar(
            select(Document.id).where(
                Document.id == document_id,
                Document.user_id == user_id
            )
        )

        if owned_document is None:
            raise FingerprintRepositoryError(
                "Document not found in this account."
            )

        # Prevent accidental overwriting.

        if self.session.get(
            DocumentFingerprintRecord,
            document_id
        ) is not None:

            raise FingerprintRepositoryError(
                "Fingerprint already exists."
            )

        record = DocumentFingerprintRecord(
            document_id=document_id,
            file_hash=fingerprint.file_hash,
            text_hash=fingerprint.text_hash,
            financial_fingerprint=(
                fingerprint.financial_fingerprint
            ),
            text_normalization_version=(
                fingerprint.text_normalization_version
            ),
            financial_identity_version=(
                fingerprint.financial_identity_version
            )
        )

        self.session.add(record)

        # Execute the INSERT without committing.

        self.session.flush()

        return record

    # ======================================
    # 3. RETRIEVE FINGERPRINT
    # ======================================

    def get_fingerprint(
        self,
        user_id: UUID,
        document_id: UUID
    ) -> DocumentFingerprint | None:

        self.validate_uuid(user_id, "user_id")
        self.validate_uuid(document_id, "document_id")

        statement = (
            select(DocumentFingerprintRecord)
            .join(
                Document,
                Document.id
                == DocumentFingerprintRecord.document_id
            )
            .where(
                Document.user_id == user_id,
                DocumentFingerprintRecord.document_id
                == document_id
            )
        )

        record = self.session.scalars(
            statement
        ).one_or_none()

        if record is None:
            return None

        return self.to_fingerprint(record, user_id)

    # ======================================
    # 4. FIND POTENTIAL DUPLICATES
    # ======================================

    def find_candidates(
        self,
        user_id: UUID,
        candidate: DocumentFingerprint
    ) -> list[DocumentFingerprint]:

        document_id = self.validate_scope(
            user_id, candidate
        )

        # Exact file matching does not depend on
        # text or financial normalization versions.

        conditions = [
            DocumentFingerprintRecord.file_hash
            == candidate.file_hash
        ]

        # Compare normalized text only when both
        # fingerprints use the same version.

        if candidate.text_hash is not None:

            conditions.append(
                and_(
                    DocumentFingerprintRecord.text_hash
                    == candidate.text_hash,
                    DocumentFingerprintRecord.text_normalization_version
                    == candidate.text_normalization_version
                )
            )

        # Compare financial identities only when
        # both fingerprints use the same version.

        if candidate.financial_fingerprint is not None:

            conditions.append(
                and_(
                    DocumentFingerprintRecord.financial_fingerprint
                    == candidate.financial_fingerprint,
                    DocumentFingerprintRecord.financial_identity_version
                    == candidate.financial_identity_version
                )
            )

        statement = (
            select(DocumentFingerprintRecord)
            .join(
                Document,
                Document.id
                == DocumentFingerprintRecord.document_id
            )
            .where(
                Document.user_id == user_id,

                # Do not compare a document with itself.

                DocumentFingerprintRecord.document_id
                != document_id,

                # At least one fingerprint must match.

                or_(*conditions)
            )
            .order_by(
                DocumentFingerprintRecord.document_id
            )
        )

        records = self.session.scalars(statement).all()

        return [
            self.to_fingerprint(record, user_id)
            for record in records
        ]


# ==========================================
# 5. LIVE DATABASE VERIFICATION
# ==========================================

def run_live_tests():

    import time

    from .document_repository import DocumentRepository

    from ...services.database_connection import (
        DatabaseConnection
    )

    print("=" * 65)
    print("DOCUFLOW AI - FINGERPRINT REPOSITORY TEST")
    print("=" * 65)

    started = time.perf_counter()

    database = DatabaseConnection()

    checks = []

    user_a = uuid4()
    user_b = uuid4()

    document_ids = []

    def check(name, condition):

        if not condition:
            print(f"{name}: FAILED")
            raise AssertionError(name)

        checks.append(name)
        print(f"{name}: PASSED")

    def expect_rejection(name, operation):

        try:
            operation()

        except FingerprintRepositoryError:
            check(name, True)
            return

        check(name, False)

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
                        email=f"fp-{user_a.hex}@example.com"
                    ),
                    User(
                        id=user_b,
                        email=f"fp-{user_b.hex}@example.com"
                    )
                ])

                session.flush()

                documents = DocumentRepository(session)

                repository = FingerprintRepository(session)

                def create_fingerprint(
                    owner,
                    name,
                    file_hash,
                    text_hash=None,
                    financial_hash=None,
                    version="1.0"
                ):

                    document = documents.create_document(
                        user_id=owner,
                        original_filename=name,
                        file_size_bytes=1024
                    )

                    document_ids.append(document.id)

                    fingerprint = DocumentFingerprint(
                        document_id=str(document.id),
                        scope_id=str(owner),
                        file_hash=file_hash,
                        text_hash=text_hash,
                        financial_fingerprint=financial_hash,
                        text_normalization_version=version,
                        financial_identity_version=version
                    )

                    repository.save_fingerprint(
                        owner, fingerprint
                    )

                    return fingerprint

                print("\n--- FINGERPRINT STORAGE ---")

                # Same file hash, different versions.

                exact = create_fingerprint(
                    user_a,
                    "exact.pdf",
                    "a" * 64,
                    version="2.0"
                )

                # Different file, identical normalized text.

                normalized = create_fingerprint(
                    user_a,
                    "normalized.pdf",
                    "d" * 64,
                    text_hash="b" * 64
                )

                # Different file and text, same financial identity.

                financial = create_fingerprint(
                    user_a,
                    "financial.pdf",
                    "e" * 64,
                    financial_hash="c" * 64
                )

                # Identical text and financial hashes,
                # but incompatible versions.

                incompatible = create_fingerprint(
                    user_a,
                    "incompatible.pdf",
                    "f" * 64,
                    text_hash="b" * 64,
                    financial_hash="c" * 64,
                    version="2.0"
                )

                # Another account owns this matching document.

                foreign = create_fingerprint(
                    user_b,
                    "foreign.pdf",
                    "a" * 64,
                    text_hash="b" * 64,
                    financial_hash="c" * 64
                )

                # Candidate document.

                candidate = create_fingerprint(
                    user_a,
                    "candidate.pdf",
                    "a" * 64,
                    text_hash="b" * 64,
                    financial_hash="c" * 64
                )

                session.expire_all()

                check(
                    "Fingerprint storage and retrieval",
                    repository.get_fingerprint(
                        user_a,
                        UUID(candidate.document_id)
                    ) == candidate
                )

                check(
                    "Cross-account fingerprint retrieval blocked",
                    repository.get_fingerprint(
                        user_b,
                        UUID(candidate.document_id)
                    ) is None
                )

                print("\n--- DATABASE CANDIDATE SEARCH ---")

                matches = repository.find_candidates(
                    user_a, candidate
                )

                match_ids = {
                    item.document_id for item in matches
                }

                check(
                    "All three matching levels retrieved",
                    match_ids == {
                        exact.document_id,
                        normalized.document_id,
                        financial.document_id
                    }
                )

                check(
                    "Self matching excluded",
                    candidate.document_id not in match_ids
                )

                check(
                    "Incompatible fingerprint versions excluded",
                    incompatible.document_id not in match_ids
                )

                check(
                    "Cross-account duplicates excluded",
                    foreign.document_id not in match_ids
                )

                check(
                    "Exact file matching independent of versions",
                    exact.document_id in match_ids
                )

                unique_candidate = DocumentFingerprint(
                    document_id=str(uuid4()),
                    scope_id=str(user_a),
                    file_hash="0" * 64
                )

                check(
                    "Unique document returns no candidates",
                    repository.find_candidates(
                        user_a, unique_candidate
                    ) == []
                )

                print("\n--- OWNERSHIP AND VALIDATION ---")

                # Attempt to save another user's fingerprint
                # while claiming ownership of its scope.

                foreign_claim = foreign.model_copy(
                    update={"scope_id": str(user_a)}
                )

                expect_rejection(
                    "Cross-account fingerprint writing blocked",
                    lambda: repository.save_fingerprint(
                        user_a, foreign_claim
                    )
                )

                expect_rejection(
                    "Mismatched fingerprint scope rejected",
                    lambda: repository.find_candidates(
                        user_b, candidate
                    )
                )

                expect_rejection(
                    "Existing fingerprint cannot be overwritten",
                    lambda: repository.save_fingerprint(
                        user_a, candidate
                    )
                )

                print("\n--- DUPLICATE DETECTOR INTEGRATION ---")

                detection = DuplicateDetector().detect(
                    candidate, matches
                )

                detected_types = {
                    match.matched_document_id:
                    match.strongest_match.value
                    for match in detection.matches
                }

                check(
                    "Existing duplicate detector integration",
                    detection.duplicate_detected
                    and detected_types == {
                        exact.document_id: "exact_file",
                        normalized.document_id: "normalized_text",
                        financial.document_id: "financial_identity"
                    }
                )

                print("Matching documents:", len(matches))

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

            print("Remaining synthetic users:", remaining_users)

            print(
                "Remaining synthetic documents:",
                remaining_documents
            )

            print(
                "Remaining synthetic fingerprints:",
                remaining_fingerprints
            )

            check(
                "Complete test transaction rollback",
                remaining_users == 0
                and remaining_documents == 0
                and remaining_fingerprints == 0
            )

    finally:

        database.dispose()

        print("Database Engine Disposed: YES")

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL FINGERPRINT REPOSITORY TEST SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {len(checks)}/13")
    print(f"Checks Failed: {13 - len(checks)}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if len(checks) != 13:
        raise SystemExit(1)

    print("Fingerprint Repository Verification: PASSED")
    print("ALL 13 FINGERPRINT REPOSITORY CHECKS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    run_live_tests()
