# DOCUFLOW AI - END-TO-END PERSISTENCE BENCHMARK

import time
import tempfile

from pathlib import Path
from io import BytesIO
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select, delete, func, text, or_

from backend.app.db.model_registry import (
    User,
    Document,
    DocumentFingerprintRecord,
    InvoiceRecord,
    ReceiptRecord,
    ProcessingHistoryRecord,
    DocumentReviewRecord,
    DuplicateMatchRecord
)

from backend.app.db.repositories.document_repository import (
    DocumentRepository
)

from backend.app.db.repositories.financial_repository import (
    FinancialRepository
)

from backend.app.db.repositories.fingerprint_repository import (
    FingerprintRepository
)

from backend.app.db.repositories.processing_history_repository import (
    ProcessingHistoryRepository
)

from backend.app.db.repositories.document_review_repository import (
    DocumentReviewRepository
)

from backend.app.schemas.invoice import InvoiceData
from backend.app.schemas.receipt import ReceiptData

from backend.app.services.database_connection import (
    DatabaseConnection
)

from backend.app.services.file_storage import (
    FileStorageService
)

from backend.app.services.document_upload import (
    DocumentUploadService
)

from backend.app.services.document_processing_workflow import (
    DocumentProcessingWorkflow
)

from backend.app.services.duplicate_detector import (
    DuplicateMatchType
)

from scripts.test_document_routing import (
    create_text_pdf,
    COMPLETE_RECEIPT_LINES
)


# ==========================================
# 1. TEST FIXTURE CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

FIXTURES = PROJECT_ROOT / "tests" / "fixtures"

INVOICE_FIXTURES = FIXTURES / "invoices"

SCANNED_FIXTURES = FIXTURES / "scanned_invoices"


# ==========================================
# 2. END-TO-END TEST EXECUTION
# ==========================================

def main():

    print("=" * 65)
    print("DOCUFLOW AI - END-TO-END PERSISTENCE BENCHMARK")
    print("=" * 65)

    started = time.perf_counter()

    checks = []
    timings = {}

    uploads = {}
    results = {}

    user_id = uuid4()

    database = DatabaseConnection()

    cleanup_needed = False

    def check(name, condition):

        if not condition:
            print(f"{name}: FAILED")
            raise AssertionError(name)

        checks.append(name)

        print(f"{name}: PASSED")

    # Compare financial fields without converting
    # Decimal values into floating-point numbers.

    def fields_match(data, expected):

        if data is None:
            return False

        return all(
            getattr(data, field, None) == value
            for field, value in expected.items()
        )

    try:

        with tempfile.TemporaryDirectory() as directory:

            temporary_root = Path(directory)

            storage = FileStorageService(
                temporary_root / "storage"
            )

            # Reuse existing invoice and scanned PDF fixtures.

            balanced_path = (
                INVOICE_FIXTURES / "balanced_invoice.pdf"
            )

            mismatch_path = (
                INVOICE_FIXTURES / "mismatch_invoice.pdf"
            )

            incomplete_path = (
                INVOICE_FIXTURES / "incomplete_invoice.pdf"
            )

            multipage_path = (
                INVOICE_FIXTURES / "multipage_invoice.pdf"
            )

            scanned_path = (
                SCANNED_FIXTURES
                / "scanned_balanced_invoice.pdf"
            )

            # Generate a receipt using our previously
            # tested receipt fixture.

            receipt_path = temporary_root / "receipt.pdf"

            create_text_pdf(
                receipt_path,
                COMPLETE_RECEIPT_LINES
            )

            required_files = [
                balanced_path,
                mismatch_path,
                incomplete_path,
                multipage_path,
                scanned_path,
                receipt_path
            ]

            for path in required_files:

                if not path.is_file():
                    raise RuntimeError(
                        f"Required test fixture missing: {path.name}"
                    )

            print("Required PDF Fixtures: VERIFIED")

            # ==================================
            # 3. VERIFY DATABASE AND CREATE ACCOUNT
            # ==================================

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

                from scripts.regression_schema import expected_revision

                if revision != expected_revision():
                    raise RuntimeError(
                        "Unexpected migration revision."
                    )

                print("Database Identity: VERIFIED")

                cleanup_needed = True

                session.add(
                    User(
                        id=user_id,
                        email=(
                            f"e2e-{user_id.hex}@example.com"
                        )
                    )
                )

            uploader = DocumentUploadService(
                database,
                storage
            )

            workflow = DocumentProcessingWorkflow(
                database,
                storage
            )

            # ==================================
            # 4. REUSABLE UPLOAD AND PROCESS FUNCTION
            # ==================================

            def process_document(name, source_path):

                print(f"\n--- {name.upper()} ---")

                pdf_bytes = source_path.read_bytes()

                upload = uploader.register_upload(
                    user_id=user_id,
                    original_filename=source_path.name,
                    expected_size=len(pdf_bytes),
                    source=BytesIO(pdf_bytes)
                )

                uploads[name] = upload

                process_started = time.perf_counter()

                result = workflow.process(
                    user_id=user_id,
                    document_id=upload.document_id
                )

                elapsed = (
                    time.perf_counter() - process_started
                )

                timings[name] = elapsed

                results[name] = result

                print("Status:", result.status)

                print(
                    "Processing skipped:",
                    result.processing_skipped
                )

                print(
                    "Duplicate match:",
                    result.duplicate_detection
                    .strongest_match.value
                )

                print(
                    "Requires review:",
                    result.requires_review
                )

                print(
                    "Processing time:",
                    f"{elapsed:.3f} seconds"
                )

                # Retrieve committed data using
                # an independent database session.

                with database.session_factory() as session:

                    repository = FinancialRepository(session)

                    financial_data = (
                        repository.get_financial_record(
                            user_id,
                            upload.document_id
                        )
                    )

                    document = DocumentRepository(
                        session
                    ).get_document(
                        user_id,
                        upload.document_id
                    )

                    return (
                        result,
                        financial_data,
                        document.page_count,
                        document.extraction_method
                    )

            # ==================================
            # 5. BALANCED DIGITAL INVOICE
            # ==================================

            result, data, pages, method = process_document(
                "balanced_invoice",
                balanced_path
            )

            check(
                "Balanced invoice extracted and committed correctly",
                isinstance(data, InvoiceData)
                and result.status == "processed"
                and not result.requires_review
                and not result.duplicate_detection.duplicate_detected
                and pages == 1
                and method == "digital_text"
                and fields_match(data, {
                    "invoice_number": "INV-PDF-001",
                    "currency": "INR",
                    "subtotal": Decimal("10000"),
                    "tax": Decimal("1800"),
                    "total": Decimal("11800")
                })
            )

            original_id = result.document_id

            # ==================================
            # 6. EXACT DUPLICATE
            # ==================================

            result, data, pages, method = process_document(
                "exact_duplicate",
                balanced_path
            )

            check(
                "Exact duplicate bypasses AI inference",
                result.processing_skipped
                and result.requires_review
                and result.status == "review_required"
                and result.duplicate_detection.strongest_match
                == DuplicateMatchType.EXACT_FILE
                and data is None
                and pages is None
                and any(
                    match.matched_document_id == str(original_id)
                    for match in result.duplicate_detection.matches
                )
            )

            # ==================================
            # 7. FINANCIAL MISMATCH
            # ==================================

            result, data, pages, method = process_document(
                "mismatch_invoice",
                mismatch_path
            )

            check(
                "Financial mismatch preserved and flagged",
                isinstance(data, InvoiceData)
                and result.status == "review_required"
                and result.requires_review
                and bool(result.review_reasons)
                and fields_match(data, {
                    "invoice_number": "INV-PDF-002",
                    "subtotal": Decimal("10000"),
                    "tax": Decimal("1800"),
                    "total": Decimal("12000")
                })
            )

            # ==================================
            # 8. INCOMPLETE INVOICE
            # ==================================

            result, data, pages, method = process_document(
                "incomplete_invoice",
                incomplete_path
            )

            check(
                "Missing financial information preserved",
                isinstance(data, InvoiceData)
                and result.status == "review_required"
                and result.requires_review
                and fields_match(data, {
                    "invoice_number": "INV-PDF-003",
                    "invoice_date": None,
                    "subtotal": None,
                    "tax": None,
                    "total": Decimal("5000")
                })
            )

            # ==================================
            # 9. MULTIPAGE INVOICE
            # ==================================

            result, data, pages, method = process_document(
                "multipage_invoice",
                multipage_path
            )

            check(
                "Multipage invoice processed correctly",
                isinstance(data, InvoiceData)
                and not result.processing_skipped
                and pages == 2
                and method == "digital_text"
                and fields_match(data, {
                    "invoice_number": "INV-PDF-004",
                    "subtotal": Decimal("20000"),
                    "tax": Decimal("3600"),
                    "total": Decimal("23600")
                })
            )

            # ==================================
            # 10. SCANNED INVOICE
            # ==================================

            result, data, pages, method = process_document(
                "scanned_invoice",
                scanned_path
            )

            financial_duplicate = any(
                match.matched_document_id == str(original_id)
                and DuplicateMatchType.FINANCIAL_IDENTITY
                in match.matching_types

                for match in result.duplicate_detection.matches
            )

            check(
                "Scanned invoice OCR and duplicate detection",
                isinstance(data, InvoiceData)
                and not result.processing_skipped
                and method == "ocr"
                and result.requires_review
                and result.status == "review_required"
                and financial_duplicate
                and fields_match(data, {
                    "invoice_number": "INV-PDF-001",
                    "currency": "INR",
                    "total": Decimal("11800")
                })
            )

            # ==================================
            # 11. RECEIPT PROCESSING
            # ==================================

            result, data, pages, method = process_document(
                "receipt",
                receipt_path
            )

            check(
                "Receipt classified and stored correctly",
                isinstance(data, ReceiptData)
                and not result.processing_skipped
                and not result.duplicate_detection.duplicate_detected
                and fields_match(data, {
                    "receipt_number": "COS-927",
                    "currency": "INR",
                    "subtotal": Decimal("2400"),
                    "tax": Decimal("120"),
                    "total_paid": Decimal("2520")
                })
            )

            # ==================================
            # 12. REOPEN DATABASE CONNECTION
            # ==================================

            print("\n--- COMMITTED PERSISTENCE VERIFICATION ---")

            # Close the old connection pool and create
            # a completely new database connection object.

            database.dispose()

            database = DatabaseConnection()

            with database.session_factory() as session:

                documents = DocumentRepository(session)

                fingerprints = FingerprintRepository(session)

                reviews = DocumentReviewRepository(session)

                history = ProcessingHistoryRepository(session)

                persisted_count = 0
                review_history_count = 0

                for name, upload in uploads.items():

                    document_id = upload.document_id

                    expected_result = results[name]

                    document = documents.get_document(
                        user_id,
                        document_id
                    )

                    fingerprint = fingerprints.get_fingerprint(
                        user_id,
                        document_id
                    )

                    review = reviews.get_review(
                        user_id,
                        document_id
                    )

                    attempts = history.list_history(
                        user_id,
                        document_id
                    )

                    expected_outcome = (
                        "skipped"
                        if expected_result.processing_skipped
                        else "completed"
                    )

                    stored_path = storage.get_pdf_path(
                        user_id,
                        document_id
                    )

                    if (
                        document is not None
                        and document.status == expected_result.status
                        and document.storage_key == upload.storage_key
                        and fingerprint is not None
                        and fingerprint.file_hash == upload.file_hash
                        and stored_path.stat().st_size
                        == upload.file_size_bytes
                    ):
                        persisted_count += 1

                    if (
                        review is not None
                        and review.status == "pending"
                        and review.block_automatic_registration
                        and len(attempts) == 1
                        and attempts[0].outcome == expected_outcome
                        and attempts[0].error_code is None
                    ):
                        review_history_count += 1

                print(
                    "Persisted documents verified:",
                    f"{persisted_count}/{len(uploads)}"
                )

                check(
                    "Records survive database connection recreation",
                    persisted_count == len(uploads) == 7
                )

                check(
                    "All review and history records committed",
                    review_history_count == len(uploads) == 7
                )

    finally:

        # ==================================
        # 13. CLEANUP COMMITTED TEST RECORDS
        # ==================================

        try:

            if cleanup_needed:

                print("\n--- CLEANUP VERIFICATION ---")

                document_ids = [
                    upload.document_id
                    for upload in uploads.values()
                ]

                with database.transaction() as session:

                    session.execute(
                        delete(Document).where(
                            Document.user_id == user_id
                        )
                    )

                    session.execute(
                        delete(User).where(
                            User.id == user_id
                        )
                    )

                with database.session_factory() as session:

                    remaining_users = session.scalar(
                        select(func.count())
                        .select_from(User)
                        .where(User.id == user_id)
                    )

                    remaining_documents = session.scalar(
                        select(func.count())
                        .select_from(Document)
                        .where(Document.user_id == user_id)
                    )

                    remaining_related = 0

                    models = [
                        DocumentFingerprintRecord,
                        InvoiceRecord,
                        ReceiptRecord,
                        ProcessingHistoryRecord,
                        DocumentReviewRecord
                    ]

                    for model in models:

                        remaining_related += session.scalar(
                            select(func.count())
                            .select_from(model)
                            .where(
                                model.document_id.in_(document_ids)
                            )
                        )

                    remaining_related += session.scalar(
                        select(func.count())
                        .select_from(DuplicateMatchRecord)
                        .where(
                            or_(
                                DuplicateMatchRecord
                                .candidate_document_id
                                .in_(document_ids),

                                DuplicateMatchRecord
                                .matched_document_id
                                .in_(document_ids)
                            )
                        )
                    )

                storage_removed = (
                    not temporary_root.exists()
                )

                print("Remaining users:", remaining_users)

                print(
                    "Remaining documents:",
                    remaining_documents
                )

                print(
                    "Remaining related records:",
                    remaining_related
                )

                print(
                    "Temporary storage removed:",
                    storage_removed
                )

                check(
                    "Complete database and storage cleanup",
                    remaining_users == 0
                    and remaining_documents == 0
                    and remaining_related == 0
                    and storage_removed
                )

        finally:

            database.dispose()

            print("Database Engine Disposed: YES")

    # ======================================
    # 14. PERFORMANCE BENCHMARK
    # ======================================

    print("\n" + "=" * 65)
    print("END-TO-END PROCESSING BENCHMARK")
    print("=" * 65)

    for name, elapsed in timings.items():

        print(f"{name:<25} {elapsed:>9.3f} seconds")

    original_time = timings["balanced_invoice"]

    duplicate_time = timings["exact_duplicate"]

    if duplicate_time > 0:

        speedup = original_time / duplicate_time

        reduction = (
            1 - duplicate_time / original_time
        ) * 100

        print(
            "\nExact duplicate speedup:",
            f"{speedup:.2f}x"
        )

        print(
            "Processing time reduction:",
            f"{reduction:.2f}%"
        )

    # ======================================
    # 15. FINAL SUMMARY
    # ======================================

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL END-TO-END TEST SUMMARY")
    print("=" * 65)

    print("Documents processed:", len(results))

    print(
        "AI processing skipped:",
        sum(
            result.processing_skipped
            for result in results.values()
        )
    )

    print(
        "Duplicate documents:",
        sum(
            result.duplicate_detection.duplicate_detected
            for result in results.values()
        )
    )

    print(f"Checks Passed: {len(checks)}/10")

    print(f"Checks Failed: {10 - len(checks)}")

    print(f"Execution Time: {elapsed:.3f} seconds")

    if len(checks) != 10:
        raise SystemExit(1)

    print("End-to-End Persistence Verification: PASSED")

    print("ALL 10 END-TO-END CHECKS PASSED")

    print("=" * 65)


if __name__ == "__main__":
    main()
