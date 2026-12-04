# DOCUFLOW AI - END-TO-END DUPLICATE DETECTION TESTS

import shutil
import time

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pypdf import PdfReader, PdfWriter

from backend.app.services.duplicate_aware_pipeline import (
    DuplicateAwarePipeline
)

from backend.app.services.duplicate_detector import (
    DuplicateMatchType
)

from backend.app.services.duplicate_review_policy import (
    DuplicateReviewAction
)

from backend.app.services.document_router import ProcessingRoute

from backend.app.services.hybrid_pdf_extractor import ExtractionMethod

from scripts.test_document_routing import (
    create_text_pdf,
    COMPLETE_RECEIPT_LINES
)


# ==========================================
# 1. CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = PROJECT_ROOT / "tests" / "fixtures"

ACCOUNT_A = "ACCOUNT-001"
ACCOUNT_B = "ACCOUNT-002"

EXACT = DuplicateMatchType.EXACT_FILE
TEXT = DuplicateMatchType.NORMALIZED_TEXT
FINANCIAL = DuplicateMatchType.FINANCIAL_IDENTITY
NONE = DuplicateMatchType.NO_MATCH


# ==========================================
# 2. PDF GENERATION HELPERS
# ==========================================

def rewrite_pdf_metadata(source: Path, destination: Path):
    """
    Preserve the PDF pages while changing
    the internal file representation.
    """

    writer = PdfWriter()

    try:
        with source.open("rb") as source_file:
            reader = PdfReader(source_file)

            for page in reader.pages:
                writer.add_page(page)

            writer.add_metadata({
                "/Title": "DocuFlow Metadata Test",
                "/Author": "Synthetic Test Document"
            })

            with destination.open("wb") as output:
                writer.write(output)

    finally:
        writer.close()


def create_invoice(path: Path, invoice_number: str):
    """Generate a different layout for an existing invoice."""

    create_text_pdf(path, [
        "ABC Technologies",
        "TAX INVOICE",
        f"Invoice Number: {invoice_number}",
        "Invoice Date: 05 December 2026",
        "Currency: INR",
        "Customer Copy",
        "Software development services: 8000.00",
        "Technical consultation: 2000.00",
        "Subtotal: 10000.00",
        "GST: 1800.00",
        "Total Amount: 11800.00"
    ])


# ==========================================
# 3. PREPARE TEST DOCUMENTS
# ==========================================

def prepare_documents(temp: Path):

    original = FIXTURES / "invoices" / "balanced_invoice.pdf"

    scanned = (
        FIXTURES / "scanned_invoices"
        / "scanned_balanced_invoice.pdf"
    )

    incomplete = (
        FIXTURES / "invoices" / "incomplete_invoice.pdf"
    )

    # Identical file with a different name.
    exact_copy = temp / "renamed_invoice.pdf"
    shutil.copyfile(original, exact_copy)

    # Same text, different PDF encoding and metadata.
    metadata_copy = temp / "metadata_invoice.pdf"
    rewrite_pdf_metadata(original, metadata_copy)

    # Same financial identity, different document layout.
    redesigned = temp / "redesigned_invoice.pdf"
    create_invoice(redesigned, "INV-PDF-001")

    # Different invoice identifier.
    different = temp / "different_invoice.pdf"
    create_invoice(different, "INV-NEW-999")

    # Receipt fixtures.
    receipt = temp / "receipt.pdf"
    create_text_pdf(receipt, COMPLETE_RECEIPT_LINES)

    receipt_copy = temp / "receipt_copy.pdf"
    shutil.copyfile(receipt, receipt_copy)

    redesigned_receipt = temp / "redesigned_receipt.pdf"

    create_text_pdf(
        redesigned_receipt,
        COMPLETE_RECEIPT_LINES + ["Customer Copy"]
    )

    # Unsupported document.
    unsupported = temp / "employment_letter.pdf"

    create_text_pdf(unsupported, [
        "EMPLOYMENT CONFIRMATION",
        "Employee: Example Person",
        "Position: Software Engineer",
        "Monthly Salary: INR 45000",
        "This letter confirms employment."
    ])

    return {
        "original": original,
        "exact_copy": exact_copy,
        "metadata_copy": metadata_copy,
        "redesigned": redesigned,
        "different": different,
        "scanned": scanned,
        "receipt": receipt,
        "receipt_copy": receipt_copy,
        "redesigned_receipt": redesigned_receipt,
        "incomplete": incomplete,
        "unsupported": unsupported
    }


# ==========================================
# 4. EXECUTE AND VERIFY ONE CASE
# ==========================================

def run_case(
    pipeline,
    number,
    name,
    path,
    existing,
    expected_matches,
    scope=ACCOUNT_A,
    skip=False,
    review=False,
    expected_route=None,
    expected_matched_id=None,
    expected_method=None,
    financial_available=None
):

    print("\n" + "=" * 65)
    print(f"TEST {number}/12: {name}")
    print("=" * 65)

    # Monitor the real router without replacing its behavior.
    with patch.object(
        pipeline.router,
        "process",
        wraps=pipeline.router.process
    ) as router_call:

        result = pipeline.process(
            file_path=path,
            document_id=f"DOC-{number:03}",
            scope_id=scope,
            existing_documents=existing
        )

        detection = result.duplicate_detection
        actual_match = detection.strongest_match

        print("File:", path.name)
        print("Account:", scope)
        print("Match:", actual_match.value)
        print("Processing Skipped:", result.processing_skipped)
        print("Router Calls:", router_call.call_count)

        print(
            "Duplicate Action:",
            result.duplicate_review.action.value
        )

        print("Requires Review:", result.requires_review)

        print(
            "Block Automatic Registration:",
            result.block_automatic_registration
        )

        print("Review Reasons:", result.review_reasons)

        print(
            "Processing Time:",
            result.total_processing_time_seconds,
            "seconds"
        )

        print(
            "Duplicate Evidence:",
            detection.model_dump_json(indent=4)
        )

        if result.processing_result is not None:
            print(
                "Processing Route:",
                result.processing_result.route.value
            )

        # Verify duplicate detection.
        assert actual_match in expected_matches, (
            f"Expected {expected_matches}, got {actual_match}"
        )

        assert detection.duplicate_detected == (
            actual_match != NONE
        )

        # Verify the consolidated review policy.
        assert result.processing_skipped is skip
        assert result.requires_review is review
        assert result.block_automatic_registration is review

        if review:
            assert result.review_reasons

        if skip:
            router_call.assert_not_called()

            assert result.processing_result is None
            assert result.fingerprint.text_hash is None

            assert result.duplicate_review.action == (
                DuplicateReviewAction.HOLD_EXACT_DUPLICATE
            )

        else:
            router_call.assert_called_once_with(
                path, language="eng"
            )

            assert result.processing_result is not None
            assert result.fingerprint.text_hash is not None

        if expected_route is not None:
            assert (
                result.processing_result.route == expected_route
            )

        if expected_method is not None:
            assert (
                result.processing_result.document.extraction_method
                == expected_method
            )

        if financial_available is not None:
            assert (
                result.fingerprint.financial_fingerprint is not None
            ) == financial_available

        if expected_matched_id is not None:
            assert expected_matched_id in (
                result.duplicate_review.matched_document_ids
            )

        if actual_match in {TEXT, FINANCIAL}:
            assert result.duplicate_review.action == (
                DuplicateReviewAction.MANUAL_REVIEW
            )

        if actual_match == NONE:
            assert result.duplicate_review.action == (
                DuplicateReviewAction.CONTINUE_PROCESSING
            )

        print("RESULT: PASSED")

        return result


# ==========================================
# 5. END-TO-END EVALUATION
# ==========================================

def main():

    print("=" * 65)
    print("DOCUFLOW AI - DUPLICATE DETECTION EVALUATION")
    print("=" * 65)

    pipeline = DuplicateAwarePipeline()

    existing = []
    results = []
    failures = []

    started = time.perf_counter()

    with TemporaryDirectory(
        prefix="docuflow_duplicates_"
    ) as directory:

        temp = Path(directory)
        docs = prepare_documents(temp)

        assert all(path.is_file() for path in docs.values())

        print("PDF Fixture Preparation: PASSED")

        # Helper that records every attempted test.
        def execute(**kwargs):

            try:
                result = run_case(
                    pipeline=pipeline,
                    existing=existing,
                    **kwargs
                )

            except Exception as exc:
                failures.append(
                    (kwargs["name"], repr(exc))
                )

                print("RESULT: FAILED")
                print("Error:", repr(exc))

                return None

            results.append(result)
            return result

        # ----------------------------------
        # TEST 1: Register reference invoice
        # ----------------------------------

        original = execute(
            number=1,
            name="FIRST INVOICE UPLOAD",
            path=docs["original"],
            expected_matches={NONE},
            expected_route=ProcessingRoute.INVOICE,
            financial_available=True
        )

        # Later comparisons depend on a valid baseline.
        if original is None:
            raise AssertionError(
                "Reference invoice failed. "
                "Duplicate comparisons cannot continue."
            )

        existing.append(original.fingerprint)

        # ----------------------------------
        # TESTS 2-7: Invoice comparisons
        # ----------------------------------

        exact_invoice = execute(
            number=2,
            name="IDENTICAL FILE WITH DIFFERENT NAME",
            path=docs["exact_copy"],
            expected_matches={EXACT},
            skip=True,
            review=True,
            expected_matched_id="DOC-001"
        )

        execute(
            number=3,
            name="SAME TEXT WITH DIFFERENT PDF METADATA",
            path=docs["metadata_copy"],
            expected_matches={TEXT},
            review=True,
            expected_route=ProcessingRoute.INVOICE,
            expected_matched_id="DOC-001"
        )

        execute(
            number=4,
            name="REDESIGNED INVOICE WITH SAME IDENTITY",
            path=docs["redesigned"],
            expected_matches={FINANCIAL},
            review=True,
            expected_route=ProcessingRoute.INVOICE,
            expected_matched_id="DOC-001"
        )

        execute(
            number=5,
            name="DIFFERENT INVOICE IDENTIFIER",
            path=docs["different"],
            expected_matches={NONE},
            expected_route=ProcessingRoute.INVOICE,
            financial_available=True
        )

        cross_account = execute(
            number=6,
            name="IDENTICAL FILE IN DIFFERENT ACCOUNT",
            path=docs["original"],
            expected_matches={NONE},
            scope=ACCOUNT_B,
            expected_route=ProcessingRoute.INVOICE
        )

        if cross_account is not None:
            assert (
                cross_account.duplicate_detection.documents_compared == 0
            )

        execute(
            number=7,
            name="SCANNED COPY OF ORIGINAL INVOICE",
            path=docs["scanned"],
            expected_matches={FINANCIAL, TEXT},
            review=True,
            expected_route=ProcessingRoute.INVOICE,
            expected_method=ExtractionMethod.OCR,
            expected_matched_id="DOC-001"
        )

        # ----------------------------------
        # TEST 8: Register reference receipt
        # ----------------------------------

        receipt = execute(
            number=8,
            name="FIRST RECEIPT UPLOAD",
            path=docs["receipt"],
            expected_matches={NONE},
            expected_route=ProcessingRoute.RECEIPT,
            financial_available=True
        )

        if receipt is None:
            raise AssertionError(
                "Reference receipt failed. "
                "Receipt comparisons cannot continue."
            )

        existing.append(receipt.fingerprint)

        # ----------------------------------
        # TESTS 9-10: Receipt comparisons
        # ----------------------------------

        exact_receipt = execute(
            number=9,
            name="IDENTICAL RECEIPT RE-UPLOAD",
            path=docs["receipt_copy"],
            expected_matches={EXACT},
            skip=True,
            review=True,
            expected_matched_id="DOC-008"
        )

        execute(
            number=10,
            name="REFORMATTED RECEIPT WITH SAME IDENTITY",
            path=docs["redesigned_receipt"],
            expected_matches={FINANCIAL},
            review=True,
            expected_route=ProcessingRoute.RECEIPT,
            expected_matched_id="DOC-008"
        )

        # ----------------------------------
        # TESTS 11-12: Review preservation
        # ----------------------------------

        execute(
            number=11,
            name="INCOMPLETE INVOICE",
            path=docs["incomplete"],
            expected_matches={NONE},
            review=True,
            expected_route=ProcessingRoute.INVOICE,
            financial_available=False
        )

        execute(
            number=12,
            name="UNSUPPORTED DOCUMENT",
            path=docs["unsupported"],
            expected_matches={NONE},
            review=True,
            expected_route=ProcessingRoute.UNSUPPORTED,
            financial_available=False
        )

    elapsed = time.perf_counter() - started

    # ======================================
    # 6. FINAL BENCHMARK SUMMARY
    # ======================================

    print("\n" + "=" * 65)
    print("DUPLICATE DETECTION EVALUATION SUMMARY")
    print("=" * 65)

    print(f"Tests Passed: {len(results)}/12")
    print("Tests Failed:", len(failures))

    print(
        "End-to-End Pass Rate:",
        f"{len(results) / 12 * 100:.2f}%"
    )

    skipped_count = sum(
        result.processing_skipped
        for result in results
    )

    print("Exact Duplicate Early Exits:", skipped_count)

    print(
        "Original Invoice Processing Time:",
        original.total_processing_time_seconds,
        "seconds"
    )

    if exact_invoice is not None:
        print(
            "Exact Invoice Duplicate Processing Time:",
            exact_invoice.total_processing_time_seconds,
            "seconds"
        )

        if exact_invoice.total_processing_time_seconds > 0:
            speedup = (
                original.total_processing_time_seconds
                / exact_invoice.total_processing_time_seconds
            )

            print(
                "Observed Invoice Early-exit Speedup:",
                f"{speedup:.2f}x"
            )

    if exact_receipt is not None:
        print(
            "Exact Receipt Duplicate Processing Time:",
            exact_receipt.total_processing_time_seconds,
            "seconds"
        )

    print(f"Total Evaluation Time: {elapsed:.3f} seconds")

    print("Temporary Fixtures Cleaned:", not temp.exists())

    print("\nFailed Cases:")

    if failures:
        for name, error in failures:
            print(f"- {name}: {error}")

    else:
        print("None")

    assert not failures, (
        "One or more duplicate detection tests failed."
    )

    assert len(results) == 12
    assert skipped_count == 2

    print("\nALL 12 DUPLICATE DETECTION TESTS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    main()
