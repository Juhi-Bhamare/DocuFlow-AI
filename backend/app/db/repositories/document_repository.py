# DOCUFLOW AI - DOCUMENT REPOSITORY

from uuid import UUID, uuid4

from sqlalchemy import select, text, func
from sqlalchemy.orm import Session

from ..document_model import Document
from ..user_model import User


# ==========================================
# 1. REPOSITORY CONFIGURATION
# ==========================================

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024

MAX_PAGE_SIZE = 100


class DocumentRepositoryError(ValueError):
    """Raised when repository input is invalid."""


# ==========================================
# 2. DOCUMENT REPOSITORY
# ==========================================

class DocumentRepository:
    """Manage account-scoped document database operations."""

    def __init__(self, session: Session):

        self.session = session

    @staticmethod
    def validate_uuid(value, field_name):

        if not isinstance(value, UUID):

            raise DocumentRepositoryError(
                f"{field_name} must be a valid UUID."
            )

    # ======================================
    # 3. CREATE DOCUMENT
    # ======================================

    def create_document(
        self,
        user_id: UUID,
        original_filename: str,
        file_size_bytes: int
    ) -> Document:

        self.validate_uuid(user_id, "user_id")

        if not isinstance(original_filename, str):

            raise DocumentRepositoryError(
                "Filename must be a string."
            )

        filename = original_filename.strip()

        if (
            not filename
            or len(filename) > 255
            or "/" in filename
            or "\\" in filename
            or any(
                ord(character) < 32
                or ord(character) == 127
                for character in filename
            )
            or not filename.lower().endswith(".pdf")
        ):

            raise DocumentRepositoryError(
                "A valid PDF filename is required."
            )

        if (
            type(file_size_bytes) is not int
            or not 1 <= file_size_bytes <= MAX_FILE_SIZE_BYTES
        ):

            raise DocumentRepositoryError(
                "File size must be between 1 byte and 10 MiB."
            )

        # Generate a unique document identifier.

        document_id = uuid4()

        # Never use the original filename as the storage path.

        storage_key = (
            f"documents/{user_id}/{document_id}.pdf"
        )

        document = Document(
            id=document_id,
            user_id=user_id,
            original_filename=filename,
            storage_key=storage_key,
            mime_type="application/pdf",
            file_size_bytes=file_size_bytes,
            document_type="unknown",
            status="uploaded",
            requires_review=True
        )

        # Add the document to the current database session.

        self.session.add(document)

        # Execute the INSERT and obtain database defaults.
        # The caller still controls the transaction.

        self.session.flush()

        return document

    # ======================================
    # 4. RETRIEVE A SINGLE DOCUMENT
    # ======================================

    def get_document(
        self,
        user_id: UUID,
        document_id: UUID
    ) -> Document | None:

        self.validate_uuid(user_id, "user_id")

        self.validate_uuid(document_id, "document_id")

        statement = select(Document).where(
            Document.id == document_id,
            Document.user_id == user_id
        )

        return self.session.execute(
            statement
        ).scalar_one_or_none()

    # ======================================
    # 5. LIST ACCOUNT DOCUMENTS
    # ======================================

    def list_documents(
        self,
        user_id: UUID,
        limit: int = 20,
        offset: int = 0
    ) -> list[Document]:

        self.validate_uuid(user_id, "user_id")

        if (
            type(limit) is not int
            or not 1 <= limit <= MAX_PAGE_SIZE
        ):

            raise DocumentRepositoryError(
                "Limit must be between 1 and 100."
            )

        if type(offset) is not int or offset < 0:

            raise DocumentRepositoryError(
                "Offset must be a nonnegative integer."
            )

        statement = (
            select(Document)
            .where(Document.user_id == user_id)
            .order_by(
                Document.created_at.desc(),
                Document.id.desc()
            )
            .limit(limit)
            .offset(offset)
        )

        return list(
            self.session.scalars(statement).all()
        )


# ==========================================
# 6. LIVE REPOSITORY VERIFICATION
# ==========================================

def run_live_tests():

    import time

    from ...services.database_connection import (
        DatabaseConnection
    )

    print("=" * 65)
    print("DOCUFLOW AI - DOCUMENT REPOSITORY TEST")
    print("=" * 65)

    started = time.perf_counter()

    database = DatabaseConnection()

    checks = []

    user_a = uuid4()
    user_b = uuid4()

    def check(name, condition):

        if not condition:

            print(f"{name}: FAILED")

            raise AssertionError(name)

        checks.append(name)

        print(f"{name}: PASSED")

    try:

        with database.session_factory() as session:

            try:

                # Verify the target database before writing.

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

                # Create two independent synthetic accounts.

                session.add_all([
                    User(
                        id=user_a,
                        email=f"repo-{user_a.hex}@example.com"
                    ),
                    User(
                        id=user_b,
                        email=f"repo-{user_b.hex}@example.com"
                    )
                ])

                session.flush()

                repository = DocumentRepository(session)

                print("\n--- DOCUMENT CREATION ---")

                document_a1 = repository.create_document(
                    user_id=user_a,
                    original_filename="invoice.pdf",
                    file_size_bytes=2048
                )

                document_a2 = repository.create_document(
                    user_id=user_a,
                    original_filename="receipt.pdf",
                    file_size_bytes=1024
                )

                document_b1 = repository.create_document(
                    user_id=user_b,
                    original_filename="invoice.pdf",
                    file_size_bytes=4096
                )

                # Preserve identifiers independently of
                # the SQLAlchemy session.

                a1_id = document_a1.id
                a2_id = document_a2.id
                b1_id = document_b1.id

                # Force subsequent attribute access to
                # retrieve values from PostgreSQL.

                session.expire_all()

                check(
                    "Document metadata and ownership",
                    document_a1.user_id == user_a
                    and document_a1.original_filename == "invoice.pdf"
                    and document_a1.file_size_bytes == 2048
                )

                check(
                    "Conservative document defaults",
                    document_a1.status == "uploaded"
                    and document_a1.document_type == "unknown"
                    and document_a1.requires_review is True
                    and document_a1.created_at is not None
                )

                check(
                    "Unique account-scoped storage keys",
                    document_a1.storage_key
                    == f"documents/{user_a}/{a1_id}.pdf"
                    and document_b1.storage_key
                    == f"documents/{user_b}/{b1_id}.pdf"
                    and document_a1.storage_key
                    != document_b1.storage_key
                )

                print("\n--- ACCOUNT ISOLATION ---")

                owned_document = repository.get_document(
                    user_a,
                    a1_id
                )

                check(
                    "Retrieve owned document",
                    owned_document is not None
                    and owned_document.id == a1_id
                )

                check(
                    "Cross-account document retrieval blocked",
                    repository.get_document(
                        user_b,
                        a1_id
                    ) is None
                    and repository.get_document(
                        user_a,
                        b1_id
                    ) is None
                )

                check(
                    "Nonexistent document returns None",
                    repository.get_document(
                        user_a,
                        uuid4()
                    ) is None
                )

                print("\n--- DOCUMENT LISTING ---")

                user_a_documents = repository.list_documents(
                    user_a
                )

                user_b_documents = repository.list_documents(
                    user_b
                )

                check(
                    "Account-scoped document listing",
                    {doc.id for doc in user_a_documents}
                    == {a1_id, a2_id}
                    and [doc.id for doc in user_b_documents]
                    == [b1_id]
                )

                first_page = repository.list_documents(
                    user_a,
                    limit=1,
                    offset=0
                )

                second_page = repository.list_documents(
                    user_a,
                    limit=1,
                    offset=1
                )

                third_page = repository.list_documents(
                    user_a,
                    limit=1,
                    offset=2
                )

                check(
                    "Deterministic pagination",
                    len(first_page) == 1
                    and len(second_page) == 1
                    and not third_page
                    and [
                        first_page[0].id,
                        second_page[0].id
                    ] == [
                        doc.id for doc in user_a_documents
                    ]
                )

                print("\n--- INPUT VALIDATION ---")

                invalid_operations = [

                    lambda: repository.create_document(
                        user_a, "../unsafe.pdf", 100
                    ),

                    lambda: repository.create_document(
                        user_a, "invoice.exe", 100
                    ),

                    lambda: repository.create_document(
                        user_a, "invoice.pdf", 0
                    ),

                    lambda: repository.create_document(
                        user_a, "invoice.pdf", 10485761
                    ),

                    lambda: repository.list_documents(
                        user_a, limit=101
                    ),

                    lambda: repository.list_documents(
                        user_a, offset=-1
                    ),

                    lambda: repository.get_document(
                        "invalid-user-id", a1_id
                    )
                ]

                rejected = 0

                for operation in invalid_operations:

                    try:
                        operation()

                    except DocumentRepositoryError:
                        rejected += 1

                check(
                    "Invalid repository inputs rejected",
                    rejected == len(invalid_operations)
                )

                print(
                    "Invalid inputs rejected:",
                    f"{rejected}/{len(invalid_operations)}"
                )

            finally:

                # Test data must never be committed.

                session.rollback()

                print("\nTest Transaction: ROLLED BACK")

        # Independently verify complete cleanup.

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

            print("\n--- CLEANUP VERIFICATION ---")

            print("Remaining synthetic users:", remaining_users)

            print(
                "Remaining synthetic documents:",
                remaining_documents
            )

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
    print("FINAL DOCUMENT REPOSITORY TEST SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {len(checks)}/10")

    print(f"Checks Failed: {10 - len(checks)}")

    print(f"Execution Time: {elapsed:.3f} seconds")

    if len(checks) != 10:

        raise SystemExit(1)

    print("Document Repository Verification: PASSED")

    print("ALL 10 DOCUMENT REPOSITORY CHECKS PASSED")

    print("=" * 65)


if __name__ == "__main__":

    run_live_tests()
