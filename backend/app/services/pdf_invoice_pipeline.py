# ==========================================
# DOCUFLOW AI - PDF INVOICE PIPELINE
# ==========================================

import time

from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import BaseModel

from pypdf import PdfWriter

from ..schemas.invoice import InvoiceData

from .pdf_text_extractor import (
    PDFTextExtractor,
    PDFExtractionError
)

from .invoice_pipeline import (
    InvoicePipeline,
    InvoiceProcessingResult
)

from .invoice_extractor import InvoiceExtractionError

from .financial_validator import VerificationStatus


# ==========================================
# 1. CUSTOM PIPELINE EXCEPTION
# ==========================================

class PDFInvoicePipelineError(Exception):
    """Raised when PDF invoice processing fails."""

    pass


# ==========================================
# 2. DOCUMENT METADATA MODEL
# ==========================================

class PDFDocumentMetadata(BaseModel):

    filename: str

    file_size_bytes: int

    page_count: int

    total_characters: int

    extraction_time_seconds: float

    extraction_method: str


# ==========================================
# 3. COMPLETE PDF PROCESSING RESULT
# ==========================================

class PDFInvoiceProcessingResult(BaseModel):

    document: PDFDocumentMetadata

    processing: InvoiceProcessingResult

    total_processing_time_seconds: float


# ==========================================
# 4. PDF INVOICE PIPELINE
# ==========================================

class PDFInvoicePipeline:

    def __init__(
        self,
        pdf_extractor: PDFTextExtractor | None = None,
        invoice_pipeline: InvoicePipeline | None = None
    ):

        # Initialize the PDF extraction service.

        self.pdf_extractor = (
            pdf_extractor
            if pdf_extractor is not None
            else PDFTextExtractor()
        )

        # Initialize the invoice processing service.

        self.invoice_pipeline = (
            invoice_pipeline
            if invoice_pipeline is not None
            else InvoicePipeline()
        )


    # ======================================
    # 5. PROCESS A PDF INVOICE
    # ======================================

    def process(
        self,
        file_path: str | Path
    ) -> PDFInvoiceProcessingResult:

        start_time = time.perf_counter()


        # ----------------------------------
        # STAGE 1: EXTRACT PDF TEXT
        # ----------------------------------

        try:

            pdf_result = self.pdf_extractor.extract(
                file_path
            )

        except PDFExtractionError as exc:

            raise PDFInvoicePipelineError(
                f"PDF extraction failed: {exc}"
            ) from exc


        # ----------------------------------
        # STAGE 2: CHECK OCR REQUIREMENTS
        # ----------------------------------

        # Do not send partially extracted
        # documents to the AI model.

        if pdf_result.requires_ocr:

            raise PDFInvoicePipelineError(
                "OCR is required for pages: "
                f"{pdf_result.ocr_page_numbers}. "
                "OCR processing is not implemented yet."
            )


        # Reject documents without usable text.

        if not pdf_result.full_text.strip():

            raise PDFInvoicePipelineError(
                "No usable document text was extracted."
            )


        # ----------------------------------
        # STAGE 3: PROCESS INVOICE TEXT
        # ----------------------------------

        try:

            invoice_result = self.invoice_pipeline.process(
                pdf_result.full_text
            )

        except InvoiceExtractionError as exc:

            raise PDFInvoicePipelineError(
                f"Invoice processing failed: {exc}"
            ) from exc


        # ----------------------------------
        # STAGE 4: PREPARE DOCUMENT METADATA
        # ----------------------------------

        document_metadata = PDFDocumentMetadata(

            filename=pdf_result.filename,

            file_size_bytes=pdf_result.file_size_bytes,

            page_count=pdf_result.page_count,

            total_characters=pdf_result.total_characters,

            extraction_time_seconds=(
                pdf_result.processing_time_seconds
            ),

            extraction_method="digital_text"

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

        return PDFInvoiceProcessingResult(

            document=document_metadata,

            processing=invoice_result,

            total_processing_time_seconds=round(
                elapsed_time, 3
            )

        )


# ==========================================
# 6. STANDALONE INTEGRATION TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 60)
    print("DOCUFLOW AI - END-TO-END PDF INVOICE TEST")
    print("=" * 60)

    pipeline = PDFInvoicePipeline()


    # Locate our synthetic PDF documents.

    PROJECT_ROOT = (
        Path(__file__).resolve().parents[3]
    )

    FIXTURE_DIRECTORY = (
        PROJECT_ROOT
        / "tests"
        / "fixtures"
        / "invoices"
    )


    # Define the known correct invoice values.

    test_cases = [

        {
            "name": "BALANCED PDF",

            "filename": "balanced_invoice.pdf",

            "pages": 1,

            "expected_invoice": {
                "invoice_number": "INV-PDF-001",
                "vendor_name": "ABC Technologies",
                "invoice_date": "2026-12-05",
                "currency": "INR",
                "subtotal": "10000",
                "tax": "1800",
                "total": "11800"
            },

            "expected_status": (
                VerificationStatus.BALANCED
            ),

            "requires_review": False
        },

        {
            "name": "FINANCIAL MISMATCH PDF",

            "filename": "mismatch_invoice.pdf",

            "pages": 1,

            "expected_invoice": {
                "invoice_number": "INV-PDF-002",
                "vendor_name": "ABC Technologies",
                "invoice_date": "2026-12-05",
                "currency": "INR",
                "subtotal": "10000",
                "tax": "1800",
                "total": "12000"
            },

            "expected_status": (
                VerificationStatus.MISMATCH
            ),

            "requires_review": True
        },

        {
            "name": "INCOMPLETE PDF",

            "filename": "incomplete_invoice.pdf",

            "pages": 1,

            "expected_invoice": {
                "invoice_number": "INV-PDF-003",
                "vendor_name": "XYZ Solutions",
                "invoice_date": None,
                "currency": "INR",
                "subtotal": None,
                "tax": None,
                "total": "5000"
            },

            "expected_status": (
                VerificationStatus.INCOMPLETE
            ),

            "requires_review": True
        },

        {
            "name": "MULTIPAGE PDF",

            "filename": "multipage_invoice.pdf",

            "pages": 2,

            "expected_invoice": {
                "invoice_number": "INV-PDF-004",
                "vendor_name": "Global Software Solutions",
                "invoice_date": "2026-12-05",
                "currency": "INR",
                "subtotal": "20000",
                "tax": "3600",
                "total": "23600"
            },

            "expected_status": (
                VerificationStatus.BALANCED
            ),

            "requires_review": False
        }

    ]


    passed_tests = 0

    correct_fields = 0

    total_fields = 0

    processing_times = []


    try:

        # ----------------------------------
        # TESTS 1-4: PROCESS PDF INVOICES
        # ----------------------------------

        for test_number, test_case in enumerate(
            test_cases,
            start=1
        ):

            print(
                f"\n===== TEST {test_number}: "
                f"{test_case['name']} ====="
            )

            file_path = (
                FIXTURE_DIRECTORY
                / test_case["filename"]
            )

            result = pipeline.process(file_path)

            print(
                result.model_dump_json(indent=4)
            )


            # Validate the document page count.

            assert (
                result.document.page_count
                == test_case["pages"]
            ), "Incorrect PDF page count."


            # Validate expected invoice information.

            expected_invoice = (
                InvoiceData.model_validate(
                    test_case["expected_invoice"]
                )
            )

            actual_fields = (
                result.processing.invoice.model_dump()
            )

            expected_fields = (
                expected_invoice.model_dump()
            )


            # Compare every extracted field
            # against the known original value.

            for field_name, expected_value in (
                expected_fields.items()
            ):

                total_fields += 1

                actual_value = actual_fields[field_name]

                if actual_value == expected_value:

                    correct_fields += 1

                else:

                    raise AssertionError(
                        f"Incorrect field: {field_name}. "
                        f"Expected: {expected_value}. "
                        f"Received: {actual_value}."
                    )


            # Validate financial verification status.

            assert (
                result.processing.financial_validation.status
                == test_case["expected_status"]
            ), "Incorrect financial verification status."


            # Validate the review decision.

            assert (
                result.processing.requires_review
                == test_case["requires_review"]
            ), "Incorrect review decision."


            # Record processing duration.

            processing_times.append(
                result.total_processing_time_seconds
            )

            passed_tests += 1

            print(f"\nTEST {test_number}: PASSED")


        # ----------------------------------
        # TEST 5: PDF WITHOUT DIGITAL TEXT
        # ----------------------------------

        print("\n===== TEST 5: OCR REQUIRED =====")

        with TemporaryDirectory() as temp_directory:

            blank_pdf_path = (
                Path(temp_directory) / "blank.pdf"
            )

            writer = PdfWriter()

            writer.add_blank_page(
                width=595,
                height=842
            )

            with blank_pdf_path.open("wb") as pdf_file:

                writer.write(pdf_file)

            try:

                pipeline.process(blank_pdf_path)

            except PDFInvoicePipelineError as exc:

                assert "OCR is required" in str(exc)

                print(
                    "PDF without digital text "
                    "correctly blocked."
                )

                print(f"Reason: {exc}")

                passed_tests += 1

            else:

                raise AssertionError(
                    "A document requiring OCR "
                    "was incorrectly processed."
                )

        print("TEST 5: PASSED")


        # ----------------------------------
        # TEST 6: MISSING PDF FILE
        # ----------------------------------

        print("\n===== TEST 6: MISSING FILE =====")

        with TemporaryDirectory() as temp_directory:

            missing_path = (
                Path(temp_directory) / "missing.pdf"
            )

            try:

                pipeline.process(missing_path)

            except PDFInvoicePipelineError as exc:

                assert "not found" in str(exc)

                print("Missing PDF correctly rejected.")

                print(f"Reason: {exc}")

                passed_tests += 1

            else:

                raise AssertionError(
                    "Missing PDF was incorrectly accepted."
                )

        print("TEST 6: PASSED")


        # ----------------------------------
        # FINAL PERFORMANCE SUMMARY
        # ----------------------------------

        field_accuracy = (
            correct_fields / total_fields * 100
            if total_fields > 0
            else 0
        )

        average_processing_time = (
            sum(processing_times) / len(processing_times)
            if processing_times
            else 0
        )

        print("\n" + "=" * 60)

        print("END-TO-END PDF PROCESSING SUMMARY")

        print("=" * 60)

        print(f"Tests Passed: {passed_tests}/6")

        print(
            f"Correct Fields: "
            f"{correct_fields}/{total_fields}"
        )

        print(
            f"Field Accuracy: {field_accuracy:.2f}%"
        )

        print(
            "Average PDF Processing Time: "
            f"{average_processing_time:.3f} seconds"
        )

        print("\nALL 6 PDF INVOICE PIPELINE TESTS PASSED")

        print("=" * 60)


    except (
        PDFInvoicePipelineError,
        AssertionError
    ) as exc:

        print("\nPDF INVOICE PIPELINE TEST: FAILED")

        print(f"Error: {exc}")

        print(
            f"Tests completed successfully: "
            f"{passed_tests}/6"
        )

        raise SystemExit(1)
