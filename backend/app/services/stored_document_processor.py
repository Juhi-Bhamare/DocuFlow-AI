# DOCUFLOW AI - STORED DOCUMENT PROCESSOR

from uuid import UUID, uuid4

from sqlalchemy import select, delete, func, text

from ..db.model_registry import User, Document

from ..db.repositories.document_repository import (
    DocumentRepository
)

from ..db.repositories.financial_repository import (
    FinancialRepository
)

from ..db.repositories.document_review_repository import (
    DocumentReviewRepository
)

from .database_connection import DatabaseConnection

from .database_document_processor import (
    DatabaseDocumentProcessor
)

from .document_persistence import PersistenceResult

from .file_storage import (
    FileStorageService,
    FileStorageError
)


class StoredDocumentProcessingError(ValueError):
    """Raised when a stored document cannot be processed."""


# ==========================================
# 1. STORED DOCUMENT PROCESSOR
# ==========================================

class StoredDocumentProcessor:

    def __init__(
        self,
        database: DatabaseConnection,
        storage: FileStorageService,
        processor: DatabaseDocumentProcessor | None = None
    ):

        self.database = database
        self.storage = storage

        self.processor = (
            processor
            if processor is not None
            else DatabaseDocumentProcessor(database)
        )

    def process(
        self,
        user_id: UUID,
        document_id: UUID,
        language: str = "eng"
    ) -> PersistenceResult:

        # Validate the incoming identifiers.

        if not isinstance(user_id, UUID):

            raise StoredDocumentProcessingError(
                "User ID must be a UUID."
            )

        if not isinstance(document_id, UUID):

            raise StoredDocumentProcessingError(
                "Document ID must be a UUID."
            )

        # Retrieve account-scoped document metadata.

        with self.database.session_factory() as session:

            repository = DocumentRepository(session)

            document = repository.get_document(
                user_id,
                document_id
            )

            if document is None:

                raise StoredDocumentProcessingError(
                    "Document not found in this account."
                )

            if document.status != "uploaded":

                raise StoredDocumentProcessingError(
                    "Document is not awaiting processing."
                )

            registered_key = document.storage_key
            expected_size = document.file_size_bytes

        # The database session is now closed.

        try:

            # Calculate the expected storage key internally.
            # Never accept a file path from the user.

            expected_key = self.storage.build_storage_key(
                user_id,
                document_id
            )

            if registered_key != expected_key:

                raise StoredDocumentProcessingError(
                    "Document storage key is inconsistent."
                )

            file_path = self.storage.get_pdf_path(
                user_id,
                document_id
            )

            if file_path.stat().st_size != expected_size:

                raise StoredDocumentProcessingError(
                    "Stored file size does not match metadata."
                )

        except (FileStorageError, OSError):

            raise StoredDocumentProcessingError(
                "Stored PDF could not be accessed safely."
            ) from None

        # Reuse the existing database-backed AI processor.

        return self.processor.process(
            user_id=user_id,
            document_id=document_id,
            file_path=file_path,
            language=language
        )


# ==========================================
# 2. LIVE INTEGRATION TESTS
# ==========================================

def run_live_tests():

    import time
    import tempfile

    from pathlib import Path
    from io import BytesIO
    from decimal import Decimal

    from .document_upload import DocumentUploadService
    from .duplicate_detector import DuplicateMatchType

    print("=" * 65)
    print("DOCUFLOW AI - STORED DOCUMENT PROCESSOR TEST")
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

    pdf_bytes = invoice_path.read_bytes()
    pdf_size = len(pdf_bytes)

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

        except StoredDocumentProcessingError:
            return True

        return False

    try:

        with tempfile.TemporaryDirectory() as directory:

            storage = FileStorageService(directory)

            uploader = DocumentUploadService(
                database,
                storage
            )

            processor = StoredDocumentProcessor(
                database,
                storage
            )

            # Create synthetic test accounts.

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
                        email=f"stored-{user_a.hex}@example.com"
                    ),
                    User(
                        id=user_b,
                        email=f"stored-{user_b.hex}@example.com"
                    )
                ])

            # Upload real PDF files through our upload service.

            def upload(filename):

                return uploader.register_upload(
                    user_id=user_a,
                    original_filename=filename,
                    expected_size=pdf_size,
                    source=BytesIO(pdf_bytes)
                )

            original = upload("invoice.pdf")
            duplicate = upload("invoice_copy.pdf")
            inconsistent = upload("inconsistent.pdf")

            # Simulate missing and inconsistent storage metadata.

            with database.transaction() as session:

                documents = DocumentRepository(session)

                missing_id = documents.create_document(
                    user_a,
                    "missing.pdf",
                    pdf_size
                ).id

                inconsistent_document = documents.get_document(
                    user_a,
                    inconsistent.document_id
                )

                inconsistent_document.storage_key = (
                    f"documents/{user_a}/{uuid4()}.pdf"
                )

            print("\n--- SECURITY AND STORAGE VALIDATION ---")

            check(
                "Cross-account processing blocked",
                rejected(
                    lambda: processor.process(
                        user_b,
                        original.document_id
                    )
                )
            )

            check(
                "Nonexistent document rejected",
                rejected(
                    lambda: processor.process(
                        user_a,
                        uuid4()
                    )
                )
            )

            check(
                "Missing stored PDF rejected",
                rejected(
                    lambda: processor.process(
                        user_a,
                        missing_id
                    )
                )
            )

            check(
                "Inconsistent storage key rejected",
                rejected(
                    lambda: processor.process(
                        user_a,
                        inconsistent.document_id
                    )
                )
            )

            print("\n--- REAL STORED PDF PROCESSING ---")

            first_started = time.perf_counter()

            result = processor.process(
                user_a,
                original.document_id
            )

            first_elapsed = (
                time.perf_counter() - first_started
            )

            check(
                "Uploaded PDF processed without external path",
                result.document_id == original.document_id
                and result.status == "processed"
                and not result.processing_skipped
                and not result.duplicate_detection.duplicate_detected
            )

            print(
                "Original processing time:",
                f"{first_elapsed:.3f} seconds"
            )

            # Retrieve committed financial and review records.

            with database.session_factory() as session:

                financial = FinancialRepository(session)
                reviews = DocumentReviewRepository(session)

                invoice = financial.get_financial_record(
                    user_a,
                    original.document_id
                )

                review = reviews.get_review(
                    user_a,
                    original.document_id
                )

                check(
                    "Financial data and pending review committed",
                    invoice is not None
                    and invoice.invoice_number == "INV-PDF-001"
                    and invoice.total == Decimal("11800")
                    and review is not None
                    and review.status == "pending"
                    and review.block_automatic_registration
                )

            print("\n--- STORED DUPLICATE PROCESSING ---")

            duplicate_started = time.perf_counter()

            duplicate_result = processor.process(
                user_a,
                duplicate.document_id
            )

            duplicate_elapsed = (
                time.perf_counter() - duplicate_started
            )

            check(
                "Stored duplicate skips AI processing",
                duplicate_result.processing_skipped
                and duplicate_result.status == "review_required"
                and duplicate_result.duplicate_detection
                .strongest_match == DuplicateMatchType.EXACT_FILE
            )

            print(
                "Duplicate processing time:",
                f"{duplicate_elapsed:.3f} seconds"
            )

            check(
                "Repeated document processing rejected",
                rejected(
                    lambda: processor.process(
                        user_a,
                        original.document_id
                    )
                )
            )

    finally:

        try:

            if cleanup_needed:

                print("\n--- CLEANUP VERIFICATION ---")

                # Remove only our synthetic test records.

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

                storage_removed = not Path(directory).exists()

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
                    storage_removed
                )

                check(
                    "Complete database and storage cleanup",
                    remaining_users == 0
                    and remaining_documents == 0
                    and storage_removed
                )

        finally:

            database.dispose()

            print("Database Engine Disposed: YES")

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL STORED DOCUMENT PROCESSOR SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {len(checks)}/9")
    print(f"Checks Failed: {9 - len(checks)}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if len(checks) != 9:
        raise SystemExit(1)

    print("Stored Document Processor Verification: PASSED")
    print("ALL 9 INTEGRATION CHECKS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    run_live_tests()