# ==========================================
# DOCUFLOW AI - HYBRID INVOICE PIPELINE
# ==========================================

import json
import time

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pydantic import BaseModel

from pypdf import PdfReader, PdfWriter

from ..schemas.invoice import InvoiceData

from .hybrid_pdf_extractor import (
    HybridPDFExtractor,
    HybridPDFExtractionResult,
    HybridPDFExtractionError,
    ExtractionMethod
)

from .invoice_pipeline import (
    InvoicePipeline,
    InvoiceProcessingResult
)

from .invoice_extractor import InvoiceExtractionError

from .financial_validator import VerificationStatus


# ==========================================
# 1. PIPELINE CONFIGURATION
# ==========================================

DEFAULT_LANGUAGE = "eng"

# Conservative temporary input limit for
# our current 4096-token model context.
#
# This is NOT an exact tokenizer-based limit.
# Long-document processing will be added later.

MAX_SERIALIZED_INPUT_BYTES = 2000


# ==========================================
# 2. CUSTOM EXCEPTION
# ==========================================

class HybridInvoicePipelineError(Exception):
    """Raised when hybrid invoice processing fails."""

    pass


# ==========================================
# 3. COMPLETE PROCESSING RESULT
# ==========================================

class HybridInvoiceProcessingResult(BaseModel):

    document: HybridPDFExtractionResult

    processing: InvoiceProcessingResult

    requires_review: bool

    review_reasons: list[str]

    total_processing_time_seconds: float


# ==========================================
# 4. UNIFIED HYBRID INVOICE PIPELINE
# ==========================================

class HybridInvoicePipeline:

    def __init__(
        self,
        document_extractor: HybridPDFExtractor | None = None,
        invoice_pipeline: InvoicePipeline | None = None
    ):

        self.document_extractor = (
            document_extractor
            if document_extractor is not None
            else HybridPDFExtractor()
        )

        self.invoice_pipeline = (
            invoice_pipeline
            if invoice_pipeline is not None
            else InvoicePipeline()
        )


    def process(
        self,
        file_path: str | Path,
        language: str = DEFAULT_LANGUAGE
    ) -> HybridInvoiceProcessingResult:

        start_time = time.perf_counter()


        # ----------------------------------
        # STAGE 1: EXTRACT DOCUMENT TEXT
        # ----------------------------------

        try:

            document_result = (
                self.document_extractor.extract(
                    file_path,
                    language=language
                )
            )

        except HybridPDFExtractionError as exc:

            raise HybridInvoicePipelineError(
                f"Document extraction failed: {exc}"
            ) from exc


        # ----------------------------------
        # STAGE 2: VALIDATE AI INPUT
        # ----------------------------------

        if not document_result.full_text.strip():

            raise HybridInvoicePipelineError(
                "No usable document text was extracted."
            )


        # Estimate serialized document input size.
        # ASCII escaping makes this more conservative
        # for non-English characters.

        serialized_input = json.dumps(
            {
                "invoice_text": document_result.full_text
            },
            ensure_ascii=True
        )

        input_size = len(
            serialized_input.encode("utf-8")
        )


        # Do not silently truncate long documents.

        if input_size > MAX_SERIALIZED_INPUT_BYTES:

            raise HybridInvoicePipelineError(
                "Document text exceeds the current "
                "AI input safety limit. "
                "Long-document processing is not "
                "implemented yet."
            )


        # ----------------------------------
        # STAGE 3: PROCESS INVOICE WITH AI
        # ----------------------------------

        try:

            invoice_result = (
                self.invoice_pipeline.process(
                    document_result.full_text
                )
            )

        except InvoiceExtractionError as exc:

            raise HybridInvoicePipelineError(
                f"Invoice extraction failed: {exc}"
            ) from exc


        # ----------------------------------
        # STAGE 4: COMBINE REVIEW REASONS
        # ----------------------------------

        review_reasons = []


        # Preserve OCR quality warnings.

        for reason in document_result.review_reasons:

            review_reasons.append(
                f"OCR: {reason}"
            )


        # Preserve invoice validation warnings.

        for reason in invoice_result.review_reasons:

            review_reasons.append(
                f"Invoice: {reason}"
            )


        # Remove exact duplicate reasons while
        # preserving their original order.

        review_reasons = list(
            dict.fromkeys(review_reasons)
        )


        # Either component can trigger review.

        requires_review = (
            document_result.requires_review
            or invoice_result.requires_review
            or bool(review_reasons)
        )


        # ----------------------------------
        # STAGE 5: CALCULATE TOTAL TIME
        # ----------------------------------

        elapsed_time = (
            time.perf_counter() - start_time
        )


        # ----------------------------------
        # STAGE 6: RETURN COMPLETE RESULT
        # ----------------------------------

        return HybridInvoiceProcessingResult(

            document=document_result,

            processing=invoice_result,

            requires_review=requires_review,

            review_reasons=review_reasons,

            total_processing_time_seconds=round(
                elapsed_time, 3
            )

        )


# ==========================================
# 5. SYNTHETIC TEST GROUND TRUTH
# ==========================================

TEST_CASES = [

    {
        "filename": "balanced_invoice.pdf",
        "pages": 1,
        "invoice": {
            "invoice_number": "INV-PDF-001",
            "vendor_name": "ABC Technologies",
            "invoice_date": "2026-12-05",
            "currency": "INR",
            "subtotal": "10000",
            "tax": "1800",
            "total": "11800"
        },
        "status": VerificationStatus.BALANCED,
        "requires_review": False
    },

    {
        "filename": "mismatch_invoice.pdf",
        "pages": 1,
        "invoice": {
            "invoice_number": "INV-PDF-002",
            "vendor_name": "ABC Technologies",
            "invoice_date": "2026-12-05",
            "currency": "INR",
            "subtotal": "10000",
            "tax": "1800",
            "total": "12000"
        },
        "status": VerificationStatus.MISMATCH,
        "requires_review": True
    },

    {
        "filename": "incomplete_invoice.pdf",
        "pages": 1,
        "invoice": {
            "invoice_number": "INV-PDF-003",
            "vendor_name": "XYZ Solutions",
            "invoice_date": None,
            "currency": "INR",
            "subtotal": None,
            "tax": None,
            "total": "5000"
        },
        "status": VerificationStatus.INCOMPLETE,
        "requires_review": True
    },

    {
        "filename": "multipage_invoice.pdf",
        "pages": 2,
        "invoice": {
            "invoice_number": "INV-PDF-004",
            "vendor_name": "Global Software Solutions",
            "invoice_date": "2026-12-05",
            "currency": "INR",
            "subtotal": "20000",
            "tax": "3600",
            "total": "23600"
        },
        "status": VerificationStatus.BALANCED,
        "requires_review": False
    }

]


# ==========================================
# 6. DISPLAY PROCESSING RESULT
# ==========================================

def display_result(
    result: HybridInvoiceProcessingResult
):

    print("\nFilename:", result.document.filename)

    print(
        "Extraction Method:",
        result.document.extraction_method.value
    )

    print("Pages:", result.document.page_count)

    print(
        "Digital Pages:",
        result.document.digital_page_numbers
    )

    print(
        "OCR Pages:",
        result.document.ocr_page_numbers
    )

    print(
        "Mean OCR Confidence:",
        result.document.mean_ocr_page_confidence
    )


    print("\n===== EXTRACTED INVOICE =====")

    print(
        result.processing.invoice.model_dump_json(
            indent=4
        )
    )


    print("\n===== FINANCIAL VERIFICATION =====")

    print(
        result.processing.financial_validation
        .model_dump_json(indent=4)
    )


    print("\n===== FINAL REVIEW DECISION =====")

    print(
        "OCR Review Required:",
        result.document.requires_review
    )

    print(
        "Invoice Review Required:",
        result.processing.requires_review
    )

    print(
        "Final Review Required:",
        result.requires_review
    )

    print("Review Reasons:", result.review_reasons)


    print("\n===== PERFORMANCE =====")

    print(
        "Document Extraction:",
        result.document.processing_time_seconds,
        "seconds"
    )

    print(
        "Invoice Processing:",
        result.processing.total_processing_time_seconds,
        "seconds"
    )

    print(
        "Total Processing:",
        result.total_processing_time_seconds,
        "seconds"
    )


# ==========================================
# 7. VERIFY EXTRACTED INVOICE
# ==========================================

def verify_invoice(
    result: HybridInvoiceProcessingResult,
    test_case: dict,
    expected_method: ExtractionMethod
) -> tuple[int, int]:

    assert (
        result.document.extraction_method
        == expected_method
    ), "Incorrect extraction method."

    assert (
        result.document.page_count
        == test_case["pages"]
    ), "Incorrect page count."


    # Convert ground truth into the same
    # Pydantic schema used by our application.

    expected_invoice = InvoiceData.model_validate(
        test_case["invoice"]
    )

    expected_fields = expected_invoice.model_dump()

    actual_fields = (
        result.processing.invoice.model_dump()
    )

    correct_fields = 0


    # Compare each field independently.

    for field, expected_value in expected_fields.items():

        actual_value = actual_fields[field]

        assert actual_value == expected_value, (
            f"Incorrect field: {field}. "
            f"Expected: {expected_value}. "
            f"Received: {actual_value}."
        )

        correct_fields += 1

        print(f"[PASS] {field}: {actual_value}")


    # Verify financial classification.

    assert (
        result.processing.financial_validation.status
        == test_case["status"]
    ), "Incorrect financial status."


    # Verify invoice-level review decision.

    assert (
        result.processing.requires_review
        == test_case["requires_review"]
    ), "Incorrect invoice review decision."


    # Verify final combined review decision.

    expected_review = (
        test_case["requires_review"]
        or result.document.requires_review
    )

    assert (
        result.requires_review == expected_review
    ), "Incorrect combined review decision."


    # Ensure all review reasons survive integration.

    for reason in result.document.review_reasons:

        assert f"OCR: {reason}" in result.review_reasons

    for reason in result.processing.review_reasons:

        assert f"Invoice: {reason}" in result.review_reasons


    return correct_fields, len(expected_fields)


# ==========================================
# 8. CREATE TEMPORARY MIXED PDF
# ==========================================

def create_hybrid_pdf(
    digital_path: Path,
    scanned_path: Path,
    output_path: Path
):

    with (
        digital_path.open("rb") as digital_file,
        scanned_path.open("rb") as scanned_file
    ):

        digital_reader = PdfReader(digital_file)

        scanned_reader = PdfReader(scanned_file)

        writer = PdfWriter()

        # First page contains digital text.

        writer.add_page(
            digital_reader.pages[0]
        )

        # Second page contains only an image.

        writer.add_page(
            scanned_reader.pages[1]
        )

        with output_path.open("wb") as output_file:

            writer.write(output_file)


# ==========================================
# 9. STANDALONE INTEGRATION TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 60)

    print("DOCUFLOW AI - HYBRID INVOICE PIPELINE TEST")

    print("=" * 60)


    pipeline = HybridInvoicePipeline()

    PROJECT_ROOT = Path(__file__).resolve().parents[3]

    DIGITAL_DIRECTORY = (
        PROJECT_ROOT
        / "tests"
        / "fixtures"
        / "invoices"
    )

    SCANNED_DIRECTORY = (
        PROJECT_ROOT
        / "tests"
        / "fixtures"
        / "scanned_invoices"
    )


    passed_tests = 0

    total_fields = 0

    correct_fields = 0

    digital_times = []

    scanned_times = []

    scanned_balanced_document = None


    # --------------------------------------
    # TESTS 1-8: DIGITAL AND SCANNED PDFS
    # --------------------------------------

    for expected_method, directory, prefix in [

        (
            ExtractionMethod.DIGITAL_TEXT,
            DIGITAL_DIRECTORY,
            ""
        ),

        (
            ExtractionMethod.OCR,
            SCANNED_DIRECTORY,
            "scanned_"
        )

    ]:

        for test_case in TEST_CASES:

            filename = prefix + test_case["filename"]

            test_number = passed_tests + 1

            print(
                f"\n===== TEST {test_number}: "
                f"{filename.upper()} ====="
            )

            result = pipeline.process(
                directory / filename
            )

            display_result(result)


            correct, evaluated = verify_invoice(

                result,

                test_case,

                expected_method

            )

            correct_fields += correct

            total_fields += evaluated


            if expected_method == ExtractionMethod.OCR:

                scanned_times.append(
                    result.total_processing_time_seconds
                )

                if test_case["filename"] == "balanced_invoice.pdf":

                    scanned_balanced_document = result.document

            else:

                digital_times.append(
                    result.total_processing_time_seconds
                )


            passed_tests += 1

            print(f"\nTEST {test_number}: PASSED")


    # --------------------------------------
    # TEST 9: MIXED DIGITAL AND SCANNED PDF
    # --------------------------------------

    print("\n===== TEST 9: HYBRID INVOICE =====")

    with TemporaryDirectory() as temp_directory:

        hybrid_path = (
            Path(temp_directory)
            / "hybrid_invoice.pdf"
        )

        create_hybrid_pdf(

            DIGITAL_DIRECTORY / "multipage_invoice.pdf",

            SCANNED_DIRECTORY
            / "scanned_multipage_invoice.pdf",

            hybrid_path

        )

        result = pipeline.process(hybrid_path)

        display_result(result)

        correct, evaluated = verify_invoice(

            result,

            TEST_CASES[3],

            ExtractionMethod.HYBRID

        )

        correct_fields += correct

        total_fields += evaluated

        assert result.document.digital_page_numbers == [1]

        assert result.document.ocr_page_numbers == [2]

        hybrid_time = result.total_processing_time_seconds

    passed_tests += 1

    print("\nTEST 9: PASSED")


    # --------------------------------------
    # TEST 10: SIMULATED OCR QUALITY WARNING
    # --------------------------------------

    print("\n===== TEST 10: OCR REVIEW PROPAGATION =====")


    # Use a previously extracted real document.
    # Inject a simulated OCR warning to test the
    # review logic independently of OCR behavior.

    assert scanned_balanced_document is not None

    simulated_document = (
        scanned_balanced_document.model_copy(
            update={
                "requires_review": True,
                "review_reasons": [
                    "Page 1: Simulated low OCR confidence."
                ]
            }
        )
    )


    with patch.object(

        pipeline.document_extractor,

        "extract",

        return_value=simulated_document

    ):

        result = pipeline.process(

            SCANNED_DIRECTORY
            / "scanned_balanced_invoice.pdf"

        )


    assert result.document.requires_review is True

    assert result.processing.requires_review is False

    assert result.requires_review is True

    assert (

        "OCR: Page 1: Simulated low OCR confidence."

        in result.review_reasons

    )


    print("Simulated OCR Warning: True")

    print("Financial Review Required:", result.processing.requires_review)

    print("Final Review Required:", result.requires_review)

    print("Review Reasons:", result.review_reasons)

    passed_tests += 1

    print("TEST 10: PASSED")


    # --------------------------------------
    # TEST 11: UNREADABLE DOCUMENT
    # --------------------------------------

    print("\n===== TEST 11: UNREADABLE DOCUMENT =====")


    with TemporaryDirectory() as temp_directory:

        unreadable_path = (
            Path(temp_directory)
            / "unreadable_invoice.pdf"
        )

        writer = PdfWriter()

        writer.add_blank_page(
            width=595,
            height=842
        )

        with unreadable_path.open("wb") as output_file:

            writer.write(output_file)


        # Confirm that invalid documents never
        # reach our AI invoice pipeline.

        with patch.object(

            pipeline.invoice_pipeline,

            "process",

            side_effect=AssertionError(
                "Unreadable document reached the AI."
            )

        ):

            try:

                pipeline.process(unreadable_path)

            except HybridInvoicePipelineError as exc:

                assert "No readable text" in str(exc)

                print(f"Correctly rejected: {exc}")

            else:

                raise AssertionError(
                    "Unreadable document was accepted."
                )


    passed_tests += 1

    print("TEST 11: PASSED")


    # --------------------------------------
    # TEST 12: MISSING PDF FILE
    # --------------------------------------

    print("\n===== TEST 12: MISSING PDF =====")


    with TemporaryDirectory() as temp_directory:

        missing_path = (
            Path(temp_directory)
            / "missing.pdf"
        )

        try:

            pipeline.process(missing_path)

        except HybridInvoicePipelineError as exc:

            assert "not found" in str(exc)

            print(f"Correctly rejected: {exc}")

        else:

            raise AssertionError(
                "Missing document was accepted."
            )


    passed_tests += 1

    print("TEST 12: PASSED")


    # --------------------------------------
    # TEST 13: AI INPUT SIZE PROTECTION
    # --------------------------------------

    print("\n===== TEST 13: LONG DOCUMENT PROTECTION =====")


    # Simulate an oversized extracted document
    # to isolate and verify the input size guard.

    oversized_document = (
        scanned_balanced_document.model_copy(
            update={
                "full_text": "Invoice information. " * 200
            }
        )
    )


    with patch.object(

        pipeline.document_extractor,

        "extract",

        return_value=oversized_document

    ), patch.object(

        pipeline.invoice_pipeline,

        "process",

        side_effect=AssertionError(
            "Oversized input reached the AI."
        )

    ):

        try:

            pipeline.process(
                "simulated_long_invoice.pdf"
            )

        except HybridInvoicePipelineError as exc:

            assert "input safety limit" in str(exc)

            print(f"Correctly rejected: {exc}")

        else:

            raise AssertionError(
                "Oversized input was accepted."
            )


    passed_tests += 1

    print("TEST 13: PASSED")


    # --------------------------------------
    # FINAL PERFORMANCE SUMMARY
    # --------------------------------------

    field_accuracy = (
        correct_fields / total_fields * 100
    )

    average_digital_time = (
        sum(digital_times) / len(digital_times)
    )

    average_scanned_time = (
        sum(scanned_times) / len(scanned_times)
    )


    print("\n" + "=" * 60)

    print("HYBRID INVOICE PIPELINE SUMMARY")

    print("=" * 60)

    print(f"Tests Passed: {passed_tests}/13")

    print("Digital Invoices Processed: 4")

    print("Scanned Invoices Processed: 4")

    print("Mixed Invoices Processed: 1")

    print(
        f"Correct Fields: "
        f"{correct_fields}/{total_fields}"
    )

    print(
        f"Field Accuracy: {field_accuracy:.2f}%"
    )

    print(
        f"Average Digital Processing Time: "
        f"{average_digital_time:.3f} seconds"
    )

    print(
        f"Average Scanned Processing Time: "
        f"{average_scanned_time:.3f} seconds"
    )

    print(
        f"Mixed PDF Processing Time: "
        f"{hybrid_time:.3f} seconds"
    )

    print("OCR Review Propagation: PASSED")

    print("Unreadable Document Protection: PASSED")

    print("Long Document Protection: PASSED")

    print("\nALL 13 HYBRID INVOICE PIPELINE TESTS PASSED")

    print("=" * 60)
