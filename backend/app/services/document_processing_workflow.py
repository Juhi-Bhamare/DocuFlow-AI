# DOCUFLOW AI - DOCUMENT PROCESSING WORKFLOW

import time

from uuid import UUID, uuid4

from sqlalchemy import select, delete, func, text

from ..db.model_registry import User, Document

from ..db.repositories.document_repository import (
    DocumentRepository
)

from ..db.repositories.processing_history_repository import (
    ProcessingHistoryRepository
)

from .database_connection import DatabaseConnection

from .file_storage import FileStorageService

from .stored_document_processor import (
    StoredDocumentProcessor,
    StoredDocumentProcessingError
)

from .database_document_processor import (
    DatabaseDocumentProcessor,
    DatabaseDocumentProcessingError
)

from .document_persistence import (
    DocumentPersistenceService,
    DocumentPersistenceError,
    PersistenceResult
)

from .duplicate_aware_pipeline import (
    DuplicateAwareProcessingError
)

from .document_router import DocumentRoutingError

from .file_hasher import FileHashError


# ==========================================
# 1. SAFE WORKFLOW ERROR
# ==========================================

class DocumentProcessingWorkflowError(ValueError):

    def __init__(
        self,
        error_code: str,
        history_recorded: bool = False
    ):

        self.error_code = error_code
        self.history_recorded = history_recorded

        super().__init__(error_code)


# ==========================================
# 2. DOCUMENT PROCESSING WORKFLOW
# ==========================================

class DocumentProcessingWorkflow:

    def __init__(
        self,
        database: DatabaseConnection,
        storage: FileStorageService,
        processor: StoredDocumentProcessor | None = None
    ):

        self.database = database

        self.processor = (
            processor
            if processor is not None
            else StoredDocumentProcessor(database, storage)
        )

    # ======================================
    # 3. VERIFY OWNERSHIP AND DOCUMENT STATUS
    # ======================================

    def verify_document(
        self,
        user_id: UUID,
        document_id: UUID
    ):

        if (
            not isinstance(user_id, UUID)
            or not isinstance(document_id, UUID)
        ):

            raise DocumentProcessingWorkflowError(
                "INVALID_DOCUMENT_IDENTIFIERS"
            )

        with self.database.session_factory() as session:

            repository = DocumentRepository(session)

            document = repository.get_document(
                user_id,
                document_id
            )

            if document is None:

                raise DocumentProcessingWorkflowError(
                    "DOCUMENT_NOT_FOUND"
                )

            if document.status != "uploaded":

                raise DocumentProcessingWorkflowError(
                    "DOCUMENT_NOT_AWAITING_PROCESSING"
                )

    # ======================================
    # 4. RECORD FAILED PROCESSING
    # ======================================

    def record_failure(
        self,
        user_id: UUID,
        document_id: UUID,
        error_code: str,
        duration_ms: int
    ) -> bool:

        with self.database.transaction() as session:

            # Coordinate with other persistence operations
            # belonging to the same account.

            persistence = DocumentPersistenceService(session)

            persistence.lock_account(user_id)

            document = session.scalars(
                select(Document).where(
                    Document.id == document_id,
                    Document.user_id == user_id
                )
            ).one_or_none()

            # Another worker may already have processed
            # this document successfully.

            if (
                document is None
                or document.status != "uploaded"
            ):

                return False

            history = ProcessingHistoryRepository(session)

            history.record_attempt(
                user_id=user_id,
                document_id=document_id,
                outcome="failed",
                duration_ms=duration_ms,
                error_code=error_code,
                details={}
            )

            # Keep the uploaded status unchanged so
            # processing can be retried later.

        return True

    # ======================================
    # 5. EXECUTE PROCESSING WORKFLOW
    # ======================================

    def process(
        self,
        user_id: UUID,
        document_id: UUID,
        language: str = "eng"
    ) -> PersistenceResult:

        # Unauthorized requests are rejected before
        # processing or failure-history creation.

        self.verify_document(user_id, document_id)

        started = time.perf_counter()

        try:

            return self.processor.process(
                user_id=user_id,
                document_id=document_id,
                language=language
            )

        except StoredDocumentProcessingError:

            error_code = "STORED_DOCUMENT_UNAVAILABLE"

        except FileHashError:

            error_code = "FILE_HASH_FAILED"

        except DatabaseDocumentProcessingError:

            error_code = "DOCUMENT_INTEGRITY_CHECK_FAILED"

        except (
            DuplicateAwareProcessingError,
            DocumentRoutingError
        ):

            error_code = "DOCUMENT_PROCESSING_FAILED"

        except DocumentPersistenceError:

            error_code = "DOCUMENT_PERSISTENCE_REJECTED"

        duration_ms = round(
            (time.perf_counter() - started) * 1000
        )

        # Never store the original exception message.
        # It could contain private document information,
        # internal file paths or other sensitive data.

        try:

            recorded = self.record_failure(
                user_id=user_id,
                document_id=document_id,
                error_code=error_code,
                duration_ms=duration_ms
            )

        except Exception:

            # Do not claim that failure history was saved
            # if its database transaction could not be confirmed.

            raise DocumentProcessingWorkflowError(
                "FAILURE_HISTORY_UNCONFIRMED"
            ) from None

        raise DocumentProcessingWorkflowError(
            error_code=error_code,
            history_recorded=recorded
        ) from None


# ==========================================
# 6. LIVE WORKFLOW TESTS
# ==========================================

def run_live_tests():

    import tempfile

    from pathlib import Path
    from io import BytesIO
    from unittest.mock import Mock, sentinel

    from .document_upload import DocumentUploadService

    print("=" * 65)
    print("DOCUFLOW AI - PROCESSING WORKFLOW TEST")
    print("=" * 65)

    started = time.perf_counter()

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

    def expect_failure(operation, code, recorded):

        try:
            operation()

        except DocumentProcessingWorkflowError as exc:

            return (
                exc.error_code == code
                and exc.history_recorded == recorded
            )

        return False

    try:

        with tempfile.TemporaryDirectory() as directory:

            storage = FileStorageService(directory)

            # Inject a simulated processing engine so
            # failure tests do not require Ollama.

            mock_processor = Mock(
                spec=DatabaseDocumentProcessor
            )

            stored_processor = StoredDocumentProcessor(
                database=database,
                storage=storage,
                processor=mock_processor
            )

            workflow = DocumentProcessingWorkflow(
                database=database,
                storage=storage,
                processor=stored_processor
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
                        email=f"workflow-{user_a.hex}@example.com"
                    ),
                    User(
                        id=user_b,
                        email=f"workflow-{user_b.hex}@example.com"
                    )
                ])

                session.flush()

                documents = DocumentRepository(session)

                missing_id = documents.create_document(
                    user_a,
                    "missing.pdf",
                    1024
                ).id

                processed = documents.create_document(
                    user_a,
                    "processed.pdf",
                    1024
                )

                processed.status = "processed"

                processed_id = processed.id

            # Upload a real synthetic invoice fixture.

            project_root = Path(__file__).resolve().parents[3]

            fixture = (
                project_root
                / "tests"
                / "fixtures"
                / "invoices"
                / "balanced_invoice.pdf"
            )

            pdf_bytes = fixture.read_bytes()

            uploader = DocumentUploadService(
                database,
                storage
            )

            uploaded = uploader.register_upload(
                user_a,
                "workflow_test.pdf",
                len(pdf_bytes),
                BytesIO(pdf_bytes)
            )

            document_id = uploaded.document_id

            def get_history(target_id):

                with database.session_factory() as session:

                    repository = ProcessingHistoryRepository(
                        session
                    )

                    return [
                        {
                            "outcome": record.outcome,
                            "error_code": record.error_code,
                            "duration_ms": record.duration_ms,
                            "details": record.details
                        }
                        for record in repository.list_history(
                            user_a,
                            target_id
                        )
                    ]

            print("\n--- FAILURE HISTORY TESTS ---")

            check(
                "Missing stored PDF failure recorded",
                expect_failure(
                    lambda: workflow.process(
                        user_a, missing_id
                    ),
                    "STORED_DOCUMENT_UNAVAILABLE",
                    True
                )
                and len(get_history(missing_id)) == 1
                and not mock_processor.process.called
            )

            # Simulate an extraction failure containing
            # information that must never enter history.

            mock_processor.process.side_effect = (
                DocumentRoutingError(
                    "PRIVATE_TEST_DOCUMENT_CONTENT"
                )
            )

            check(
                "Processing failure committed to history",
                expect_failure(
                    lambda: workflow.process(
                        user_a, document_id
                    ),
                    "DOCUMENT_PROCESSING_FAILED",
                    True
                )
                and len(get_history(document_id)) == 1
            )

            print("\n--- RETRY VERIFICATION ---")

            with database.session_factory() as session:

                document = DocumentRepository(
                    session
                ).get_document(
                    user_a,
                    document_id
                )

                retry_available = (
                    document.status == "uploaded"
                )

            check(
                "Failed document remains available for retry",
                retry_available
            )

            check(
                "Repeated failures create separate attempts",
                expect_failure(
                    lambda: workflow.process(
                        user_a, document_id
                    ),
                    "DOCUMENT_PROCESSING_FAILED",
                    True
                )
                and len(get_history(document_id)) == 2
            )

            history = get_history(document_id)

            check(
                "Safe error codes stored without raw exceptions",
                all(
                    record["outcome"] == "failed"
                    and record["error_code"]
                    == "DOCUMENT_PROCESSING_FAILED"
                    and record["duration_ms"] >= 0
                    and record["details"] == {}
                    for record in history
                )
                and "PRIVATE_TEST_DOCUMENT_CONTENT"
                not in str(history)
            )

            print("\n--- AUTHORIZATION TESTS ---")

            check(
                "Cross-account failure history creation blocked",
                expect_failure(
                    lambda: workflow.process(
                        user_b, document_id
                    ),
                    "DOCUMENT_NOT_FOUND",
                    False
                )
                and len(get_history(document_id)) == 2
            )

            check(
                "Nonexistent document rejected safely",
                expect_failure(
                    lambda: workflow.process(
                        user_a, uuid4()
                    ),
                    "DOCUMENT_NOT_FOUND",
                    False
                )
            )

            check(
                "Processed document cannot create failure history",
                expect_failure(
                    lambda: workflow.process(
                        user_a, processed_id
                    ),
                    "DOCUMENT_NOT_AWAITING_PROCESSING",
                    False
                )
                and get_history(processed_id) == []
            )

            print("\n--- SUCCESSFUL DELEGATION ---")

            # Verify successful results pass through without
            # introducing an additional failure record.

            mock_processor.process.side_effect = None

            mock_processor.process.return_value = (
                sentinel.successful_result
            )

            result = workflow.process(
                user_a,
                document_id
            )

            check(
                "Successful processing result returned unchanged",
                result is sentinel.successful_result
                and len(get_history(document_id)) == 2
            )

    finally:

        try:

            if cleanup_needed:

                print("\n--- CLEANUP VERIFICATION ---")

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

                print("Remaining users:", remaining_users)

                print(
                    "Remaining documents:",
                    remaining_documents
                )

                print(
                    "Temporary storage removed:",
                    not Path(directory).exists()
                )

                check(
                    "Complete test data cleanup",
                    remaining_users == 0
                    and remaining_documents == 0
                    and not Path(directory).exists()
                )

        finally:

            database.dispose()

            print("Database Engine Disposed: YES")

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL PROCESSING WORKFLOW TEST SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {len(checks)}/10")
    print(f"Checks Failed: {10 - len(checks)}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if len(checks) != 10:
        raise SystemExit(1)

    print("Processing Workflow Verification: PASSED")
    print("ALL 10 WORKFLOW CHECKS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    run_live_tests()