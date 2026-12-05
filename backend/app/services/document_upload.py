# DOCUFLOW AI - DOCUMENT UPLOAD SERVICE

from dataclasses import dataclass
from typing import BinaryIO
from uuid import UUID, uuid4

from sqlalchemy import select, delete, func, text

from ..db.model_registry import User, Document

from ..db.repositories.document_repository import (
    DocumentRepository,
    DocumentRepositoryError
)

from .database_connection import DatabaseConnection

from .file_storage import (
    FileStorageService,
    FileStorageError
)


class DocumentUploadError(ValueError):
    """Raised when document registration fails."""


# ==========================================
# 1. REGISTERED UPLOAD INFORMATION
# ==========================================

@dataclass(frozen=True)
class RegisteredUpload:

    document_id: UUID
    user_id: UUID
    storage_key: str
    file_size_bytes: int
    file_hash: str


# ==========================================
# 2. DOCUMENT UPLOAD SERVICE
# ==========================================

class DocumentUploadService:

    def __init__(
        self,
        database: DatabaseConnection,
        storage: FileStorageService
    ):

        self.database = database
        self.storage = storage

    def register_upload(
        self,
        user_id: UUID,
        original_filename: str,
        expected_size: int,
        source: BinaryIO
    ) -> RegisteredUpload:

        if not isinstance(user_id, UUID):
            raise DocumentUploadError(
                "User ID must be a UUID."
            )

        stored = None
        document_id = None
        commit_started = False

        try:

            with self.database.transaction() as session:

                # Verify that the account exists.

                account = session.scalar(
                    select(User.id).where(
                        User.id == user_id
                    )
                )

                if account is None:
                    raise DocumentUploadError(
                        "Account not found."
                    )

                # Register document metadata.

                repository = DocumentRepository(session)

                document = repository.create_document(
                    user_id=user_id,
                    original_filename=original_filename,
                    file_size_bytes=expected_size
                )

                document_id = document.id

                # Store the actual uploaded PDF.

                stored = self.storage.store_pdf(
                    user_id=user_id,
                    document_id=document_id,
                    source=source
                )

                # Never trust the declared file size alone.

                if stored.file_size_bytes != expected_size:
                    raise DocumentUploadError(
                        "Actual file size does not match declared size."
                    )

                # Verify consistency between database
                # metadata and filesystem storage.

                if stored.storage_key != document.storage_key:
                    raise DocumentUploadError(
                        "Storage key mismatch."
                    )

                result = RegisteredUpload(
                    document_id=document_id,
                    user_id=user_id,
                    storage_key=stored.storage_key,
                    file_size_bytes=stored.file_size_bytes,
                    file_hash=stored.file_hash
                )

                # The transaction context manager will
                # attempt to commit when this block exits.

                commit_started = True

            return result

        except Exception as exc:

            # A failed commit can have an uncertain outcome.
            # Do not delete a file that may belong to a
            # successfully committed database record.

            if commit_started:
                raise DocumentUploadError(
                    "Database commit outcome could not be "
                    "confirmed. Storage reconciliation required."
                ) from None

            # Before a commit attempt, database changes
            # are rolled back by the transaction manager.
            # Compensate by removing the stored PDF.

            if stored is not None:

                try:

                    self.storage.delete_pdf(
                        user_id,
                        document_id
                    )

                except FileStorageError:

                    raise DocumentUploadError(
                        "Upload failed and file cleanup failed. "
                        "Storage reconciliation required."
                    ) from None

            if isinstance(
                exc,
                (DocumentRepositoryError, FileStorageError)
            ):

                raise DocumentUploadError(
                    str(exc)
                ) from None

            raise


# ==========================================
# 3. LIVE UPLOAD INTEGRATION TESTS
# ==========================================

def run_live_tests():

    import time
    import hashlib
    import tempfile

    from io import BytesIO
    from pathlib import Path
    from pypdf import PdfWriter

    print("=" * 65)
    print("DOCUFLOW AI - DOCUMENT UPLOAD SERVICE TEST")
    print("=" * 65)

    started = time.perf_counter()

    database = DatabaseConnection()

    user_a = uuid4()
    user_b = uuid4()

    test_users = [user_a, user_b]

    checks = []
    cleanup_needed = False

    # Generate a valid synthetic PDF.

    writer = PdfWriter()

    writer.add_blank_page(
        width=595,
        height=842
    )

    buffer = BytesIO()

    writer.write(buffer)
    writer.close()

    pdf_bytes = buffer.getvalue()
    pdf_size = len(pdf_bytes)

    def check(name, condition):

        if not condition:
            print(f"{name}: FAILED")
            raise AssertionError(name)

        checks.append(name)
        print(f"{name}: PASSED")

    try:

        with tempfile.TemporaryDirectory() as directory:

            storage = FileStorageService(directory)

            service = DocumentUploadService(
                database,
                storage
            )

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

                print("Database Identity: VERIFIED")

                cleanup_needed = True

                session.add_all([
                    User(
                        id=user_a,
                        email=f"upload-{user_a.hex}@example.com"
                    ),
                    User(
                        id=user_b,
                        email=f"upload-{user_b.hex}@example.com"
                    )
                ])

            print("\n--- SUCCESSFUL UPLOAD ---")

            uploaded = service.register_upload(
                user_id=user_a,
                original_filename="invoice.pdf",
                expected_size=pdf_size,
                source=BytesIO(pdf_bytes)
            )

            # Retrieve committed metadata using
            # a separate database session.

            with database.session_factory() as session:

                repository = DocumentRepository(session)

                document = repository.get_document(
                    user_a,
                    uploaded.document_id
                )

                check(
                    "Document metadata committed",
                    document is not None
                    and document.status == "uploaded"
                    and document.original_filename == "invoice.pdf"
                    and document.storage_key == uploaded.storage_key
                    and document.file_size_bytes == pdf_size
                    and document.requires_review is True
                )

                check(
                    "Cross-account metadata retrieval blocked",
                    repository.get_document(
                        user_b,
                        uploaded.document_id
                    ) is None
                )

            stored_path = storage.get_pdf_path(
                user_a,
                uploaded.document_id
            )

            check(
                "Stored PDF and SHA-256 verified",
                stored_path.read_bytes() == pdf_bytes
                and uploaded.file_hash
                == hashlib.sha256(pdf_bytes).hexdigest()
            )

            # The same filename must not overwrite
            # an existing uploaded file.

            second_upload = service.register_upload(
                user_id=user_a,
                original_filename="invoice.pdf",
                expected_size=pdf_size,
                source=BytesIO(pdf_bytes)
            )

            check(
                "Repeated filename receives unique storage key",
                uploaded.document_id
                != second_upload.document_id
                and uploaded.storage_key
                != second_upload.storage_key
                and stored_path.read_bytes() == pdf_bytes
                and storage.get_pdf_path(
                    user_a,
                    second_upload.document_id
                ).read_bytes() == pdf_bytes
            )

            # Capture database and filesystem state
            # before attempting invalid uploads.

            def snapshot():

                with database.session_factory() as session:

                    document_count = session.scalar(
                        select(func.count())
                        .select_from(Document)
                        .where(
                            Document.user_id.in_(test_users)
                        )
                    )

                files = {
                    path.relative_to(storage.storage_root)
                    for path in storage.storage_root.rglob("*")
                    if path.is_file()
                }

                return document_count, files

            def reject_unchanged(name, operation):

                before = snapshot()
                rejected = False

                try:

                    operation()

                except DocumentUploadError:

                    rejected = True

                after = snapshot()

                check(
                    name,
                    rejected and before == after
                )

            print("\n--- INVALID UPLOAD TESTS ---")

            reject_unchanged(
                "File size mismatch rolled back and cleaned up",
                lambda: service.register_upload(
                    user_a,
                    "wrong_size.pdf",
                    pdf_size + 1,
                    BytesIO(pdf_bytes)
                )
            )

            invalid_bytes = b"This is not a PDF."

            reject_unchanged(
                "Invalid PDF rejected without orphan records",
                lambda: service.register_upload(
                    user_a,
                    "invalid.pdf",
                    len(invalid_bytes),
                    BytesIO(invalid_bytes)
                )
            )

            reject_unchanged(
                "Unsafe filename rejected",
                lambda: service.register_upload(
                    user_a,
                    "../unsafe.pdf",
                    pdf_size,
                    BytesIO(pdf_bytes)
                )
            )

            reject_unchanged(
                "Nonexistent account rejected",
                lambda: service.register_upload(
                    uuid4(),
                    "invoice.pdf",
                    pdf_size,
                    BytesIO(pdf_bytes)
                )
            )

        # TemporaryDirectory removes all stored test files.

        storage_removed = not Path(directory).exists()

    finally:

        try:

            if cleanup_needed:

                print("\n--- CLEANUP VERIFICATION ---")

                # Delete only records belonging to
                # our uniquely generated test accounts.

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

                print(
                    "Temporary storage removed:",
                    not Path(directory).exists()
                )

                check(
                    "Complete database and file cleanup",
                    remaining_users == 0
                    and remaining_documents == 0
                    and not Path(directory).exists()
                )

        finally:

            database.dispose()

            print("Database Engine Disposed: YES")

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL DOCUMENT UPLOAD TEST SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {len(checks)}/9")
    print(f"Checks Failed: {9 - len(checks)}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if len(checks) != 9:
        raise SystemExit(1)

    print("Document Upload Service Verification: PASSED")
    print("ALL 9 DOCUMENT UPLOAD CHECKS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    run_live_tests()