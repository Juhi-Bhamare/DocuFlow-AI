# DOCUFLOW AI - DOCUMENT REVIEW REPOSITORY

from uuid import UUID, uuid4

from sqlalchemy import select, func, text
from sqlalchemy.orm import Session

from ..document_model import Document
from ..document_review_model import DocumentReviewRecord
from ..user_model import User


MAX_REVIEW_REASONS = 100
MAX_REASON_LENGTH = 2000


class DocumentReviewRepositoryError(ValueError):
    """Raised when a document review operation is invalid."""


# ==========================================
# 1. DOCUMENT REVIEW REPOSITORY
# ==========================================

class DocumentReviewRepository:

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def validate_ids(user_id, document_id):

        if not isinstance(user_id, UUID):
            raise DocumentReviewRepositoryError(
                "User ID must be a UUID."
            )

        if not isinstance(document_id, UUID):
            raise DocumentReviewRepositoryError(
                "Document ID must be a UUID."
            )

    @staticmethod
    def validate_reasons(review_reasons):

        if not isinstance(review_reasons, list):
            raise DocumentReviewRepositoryError(
                "Review reasons must be a list."
            )

        if len(review_reasons) > MAX_REVIEW_REASONS:
            raise DocumentReviewRepositoryError(
                "Too many review reasons."
            )

        validated = []

        for reason in review_reasons:

            if not isinstance(reason, str):
                raise DocumentReviewRepositoryError(
                    "Every review reason must be a string."
                )

            reason = reason.strip()

            if (
                not reason
                or len(reason) > MAX_REASON_LENGTH
                or "\x00" in reason
            ):
                raise DocumentReviewRepositoryError(
                    "Invalid review reason."
                )

            # Avoid storing repeated warnings.

            if reason not in validated:
                validated.append(reason)

        return validated

    # ======================================
    # 2. CREATE PENDING REVIEW
    # ======================================

    def create_pending_review(
        self,
        user_id: UUID,
        document_id: UUID,
        review_reasons: list[str]
    ) -> DocumentReviewRecord:

        self.validate_ids(user_id, document_id)

        reasons = self.validate_reasons(review_reasons)

        # Verify that the account owns this document.

        owned_document = self.session.scalar(
            select(Document.id).where(
                Document.id == document_id,
                Document.user_id == user_id
            )
        )

        if owned_document is None:
            raise DocumentReviewRepositoryError(
                "Document not found in this account."
            )

        # Each document can have only one review record.

        if self.session.get(
            DocumentReviewRecord,
            document_id
        ) is not None:

            raise DocumentReviewRepositoryError(
                "A review record already exists."
            )

        review = DocumentReviewRecord(
            document_id=document_id,
            status="pending",
            review_reasons=reasons,
            block_automatic_registration=True,
            reviewer_id=None,
            reviewer_notes=None,
            reviewed_at=None
        )

        self.session.add(review)

        # Write to PostgreSQL without committing.

        self.session.flush()

        return review

    # ======================================
    # 3. RETRIEVE DOCUMENT REVIEW
    # ======================================

    def get_review(
        self,
        user_id: UUID,
        document_id: UUID
    ) -> DocumentReviewRecord | None:

        self.validate_ids(user_id, document_id)

        statement = (
            select(DocumentReviewRecord)
            .join(
                Document,
                Document.id
                == DocumentReviewRecord.document_id
            )
            .where(
                Document.user_id == user_id,
                DocumentReviewRecord.document_id
                == document_id
            )
        )

        return self.session.scalars(
            statement
        ).one_or_none()


# ==========================================
# 4. LIVE DATABASE TESTS
# ==========================================

def run_live_tests():

    import time

    from .document_repository import DocumentRepository

    from ...services.database_connection import (
        DatabaseConnection
    )

    print("=" * 65)
    print("DOCUFLOW AI - DOCUMENT REVIEW REPOSITORY TEST")
    print("=" * 65)

    started = time.perf_counter()

    database = DatabaseConnection()

    user_a = uuid4()
    user_b = uuid4()

    checks = []
    document_ids = []

    def check(name, condition):

        if not condition:
            print(f"{name}: FAILED")
            raise AssertionError(name)

        checks.append(name)
        print(f"{name}: PASSED")

    def rejected(operation):

        try:
            operation()

        except DocumentReviewRepositoryError:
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

                # Create two synthetic accounts.

                session.add_all([
                    User(
                        id=user_a,
                        email=f"review-{user_a.hex}@example.com"
                    ),
                    User(
                        id=user_b,
                        email=f"review-{user_b.hex}@example.com"
                    )
                ])

                session.flush()

                documents = DocumentRepository(session)

                repository = DocumentReviewRepository(
                    session
                )

                def create_document(owner, filename):

                    document = documents.create_document(
                        owner, filename, 2048
                    )

                    document_ids.append(document.id)

                    return document.id

                invoice_id = create_document(
                    user_a, "invoice.pdf"
                )

                clean_id = create_document(
                    user_a, "clean_invoice.pdf"
                )

                unreviewed_id = create_document(
                    user_a, "unreviewed.pdf"
                )

                foreign_id = create_document(
                    user_b, "foreign_invoice.pdf"
                )

                print("\n--- REVIEW CREATION ---")

                repository.create_pending_review(
                    user_a,
                    invoice_id,
                    [
                        "Financial total mismatch.",
                        "OCR-derived text requires verification.",
                        "Financial total mismatch."
                    ]
                )

                repository.create_pending_review(
                    user_a,
                    clean_id,
                    []
                )

                # Reload values from PostgreSQL.

                session.expire_all()

                review = repository.get_review(
                    user_a, invoice_id
                )

                check(
                    "Conservative pending review defaults",
                    review is not None
                    and review.status == "pending"
                    and review.block_automatic_registration
                    is True
                    and review.reviewer_id is None
                    and review.reviewer_notes is None
                    and review.reviewed_at is None
                    and review.created_at is not None
                )

                check(
                    "Review reasons preserved without duplicates",
                    review.review_reasons == [
                        "Financial total mismatch.",
                        "OCR-derived text requires verification."
                    ]
                )

                clean_review = repository.get_review(
                    user_a, clean_id
                )

                check(
                    "Clean document still requires approval",
                    clean_review is not None
                    and clean_review.review_reasons == []
                    and clean_review.status == "pending"
                    and clean_review.block_automatic_registration
                    is True
                )

                check(
                    "Missing review returns None",
                    repository.get_review(
                        user_a, unreviewed_id
                    ) is None
                )

                print("\n--- ACCOUNT ISOLATION ---")

                check(
                    "Cross-account review retrieval blocked",
                    repository.get_review(
                        user_b, invoice_id
                    ) is None
                )

                check(
                    "Cross-account review creation blocked",
                    rejected(
                        lambda: repository.create_pending_review(
                            user_a,
                            foreign_id,
                            ["Unauthorized review."]
                        )
                    )
                    and repository.get_review(
                        user_b, foreign_id
                    ) is None
                )

                check(
                    "Nonexistent document rejected",
                    rejected(
                        lambda: repository.create_pending_review(
                            user_a,
                            uuid4(),
                            []
                        )
                    )
                )

                print("\n--- INPUT VALIDATION ---")

                check(
                    "Existing review cannot be overwritten",
                    rejected(
                        lambda: repository.create_pending_review(
                            user_a,
                            invoice_id,
                            []
                        )
                    )
                )

                invalid_reasons = [
                    "Not a list",
                    [123],
                    [""],
                    ["   "],
                    ["x" * 2001],
                    ["Invalid\x00reason"],
                    ["Warning"] * 101
                ]

                check(
                    "Invalid review reasons rejected",
                    all(
                        rejected(
                            lambda: repository.create_pending_review(
                                user_a,
                                unreviewed_id,
                                reasons
                            )
                        )
                        for reasons in invalid_reasons
                    )
                    and repository.get_review(
                        user_a, unreviewed_id
                    ) is None
                )

                check(
                    "Invalid UUID rejected",
                    rejected(
                        lambda: repository.get_review(
                            "invalid-user-id",
                            invoice_id
                        )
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

            remaining_reviews = session.scalar(
                select(func.count())
                .select_from(DocumentReviewRecord)
                .where(
                    DocumentReviewRecord.document_id
                    .in_(document_ids)
                )
            )

            print("Remaining users:", remaining_users)

            print(
                "Remaining documents:",
                remaining_documents
            )

            print(
                "Remaining reviews:",
                remaining_reviews
            )

            check(
                "Complete test transaction rollback",
                remaining_users == 0
                and remaining_documents == 0
                and remaining_reviews == 0
            )

    finally:

        database.dispose()

        print("Database Engine Disposed: YES")

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL DOCUMENT REVIEW TEST SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {len(checks)}/11")
    print(f"Checks Failed: {11 - len(checks)}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if len(checks) != 11:
        raise SystemExit(1)

    print("Document Review Repository Verification: PASSED")
    print("ALL 11 DOCUMENT REVIEW CHECKS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    run_live_tests()