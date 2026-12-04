# DOCUFLOW AI - END-TO-END DOCUMENT ROUTING TESTS

import time

from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pypdfium2 as pdfium

from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from backend.app.schemas.invoice import InvoiceData
from backend.app.schemas.receipt import ReceiptData
from backend.app.schemas.document_classification import DocumentType

from backend.app.services.document_router import (
    DocumentRouter,
    ProcessingRoute
)

from backend.app.services.financial_validator import (
    VerificationStatus
)

from backend.app.services.hybrid_pdf_extractor import (
    ExtractionMethod
)


# ==========================================
# 1. CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

FIXTURES = PROJECT_ROOT / "tests" / "fixtures"

DIGITAL_INVOICES = FIXTURES / "invoices"
SCANNED_INVOICES = FIXTURES / "scanned_invoices"


# ==========================================
# 2. EXPECTED INVOICE DATA
# ==========================================

INVOICE_CASES = [
    {
        "filename": "balanced_invoice.pdf",
        "expected": {
            "invoice_number": "INV-PDF-001",
            "vendor_name": "ABC Technologies",
            "invoice_date": "2026-12-05",
            "currency": "INR",
            "subtotal": "10000.00",
            "tax": "1800.00",
            "total": "11800.00"
        },
        "status": VerificationStatus.BALANCED,
        "review": False
    },
    {
        "filename": "mismatch_invoice.pdf",
        "expected": {
            "invoice_number": "INV-PDF-002",
            "vendor_name": "ABC Technologies",
            "invoice_date": "2026-12-05",
            "currency": "INR",
            "subtotal": "10000.00",
            "tax": "1800.00",
            "total": "12000.00"
        },
        "status": VerificationStatus.MISMATCH,
        "review": True
    },
    {
        "filename": "incomplete_invoice.pdf",
        "expected": {
            "invoice_number": "INV-PDF-003",
            "vendor_name": "XYZ Solutions",
            "invoice_date": None,
            "currency": "INR",
            "subtotal": None,
            "tax": None,
            "total": "5000.00"
        },
        "status": VerificationStatus.INCOMPLETE,
        "review": True
    },
    {
        "filename": "multipage_invoice.pdf",
        "expected": {
            "invoice_number": "INV-PDF-004",
            "vendor_name": "Global Software Solutions",
            "invoice_date": "2026-12-05",
            "currency": "INR",
            "subtotal": "20000.00",
            "tax": "3600.00",
            "total": "23600.00"
        },
        "status": VerificationStatus.BALANCED,
        "review": False
    }
]


# ==========================================
# 3. RECEIPT FIXTURE DATA
# ==========================================

COMPLETE_RECEIPT_LINES = [
    "CEDAR OFFICE SUPPLIES",
    "PAYMENT RECEIPT",
    "Receipt Number: COS-927",
    "Payment Date: 02 December 2026",
    "Currency: INR",
    "Stationery and office materials",
    "Subtotal: 2400.00",
    "Tax: 120.00",
    "Total Paid: 2520.00",
    "Payment Method: Card",
    "Payment Successful"
]

COMPLETE_RECEIPT_EXPECTED = {
    "receipt_number": "COS-927",
    "merchant_name": "CEDAR OFFICE SUPPLIES",
    "receipt_date": "2026-12-02",
    "currency": "INR",
    "subtotal": "2400.00",
    "tax": "120.00",
    "total_paid": "2520.00",
    "payment_method": "Card"
}

INCOMPLETE_RECEIPT_LINES = [
    "PINE TREE SERVICES",
    "PAYMENT RECEIPT",
    "Total Paid: INR 735.50",
    "Payment Successful"
]

INCOMPLETE_RECEIPT_EXPECTED = {
    "receipt_number": None,
    "merchant_name": "PINE TREE SERVICES",
    "receipt_date": None,
    "currency": "INR",
    "subtotal": None,
    "tax": None,
    "total_paid": "735.50",
    "payment_method": None
}


# ==========================================
# 4. PDF FIXTURE GENERATION
# ==========================================

def create_text_pdf(path: Path, lines: list[str]):
    """Create a synthetic digital PDF."""

    pdf = canvas.Canvas(str(path), pagesize=A4)

    _, height = A4

    y = height - 70

    for index, line in enumerate(lines):

        pdf.setFont(
            "Helvetica-Bold" if index == 0 else "Helvetica",
            18 if index == 0 else 14
        )

        pdf.drawString(55, y, line)
        y -= 35

    pdf.showPage()
    pdf.save()


def create_scanned_pdf(source: Path, destination: Path):
    """
    Convert a digital PDF into an image-only PDF.

    Explicitly close native PDFium resources.
    PdfPage and PdfBitmap are not assumed to
    support the context manager protocol.
    """

    output = canvas.Canvas(str(destination))

    document = pdfium.PdfDocument(str(source))

    try:
        for index in range(len(document)):

            # Obtain the page without using 'with'.
            page = document[index]

            try:
                width, height = page.get_size()

                bitmap = page.render(scale=300 / 72)

                try:
                    # Pillow images support context managers.
                    # Close these before releasing the bitmap.

                    with bitmap.to_pil() as image:

                        with image.convert("RGB") as rgb:

                            output.setPageSize(
                                (width, height)
                            )

                            output.drawImage(
                                ImageReader(rgb),
                                0,
                                0,
                                width=width,
                                height=height
                            )

                    output.showPage()

                finally:
                    bitmap.close()

            finally:
                page.close()

    finally:
        document.close()

    output.save()

    # Verify that the generated PDF is image-only.

    with destination.open("rb") as file:

        reader = PdfReader(file)

        assert len(reader.pages) > 0

        for page in reader.pages:

            assert not (
                page.extract_text() or ""
            ).strip(), (
                "Scanned fixture contains digital text."
            )

            assert len(page.images) > 0, (
                "Scanned fixture contains no images."
            )


def create_hybrid_pdf(destination: Path):
    """Combine a digital first page and scanned second page."""

    digital_path = DIGITAL_INVOICES / "multipage_invoice.pdf"

    scanned_path = (
        SCANNED_INVOICES / "scanned_multipage_invoice.pdf"
    )

    writer = PdfWriter()

    try:
        with (
            digital_path.open("rb") as digital_file,
            scanned_path.open("rb") as scanned_file
        ):

            digital = PdfReader(digital_file)
            scanned = PdfReader(scanned_file)

            writer.add_page(digital.pages[0])
            writer.add_page(scanned.pages[1])

            with destination.open("wb") as output:
                writer.write(output)

    finally:
        writer.close()

    # Confirm the expected hybrid structure.

    with destination.open("rb") as file:

        reader = PdfReader(file)

        assert len(reader.pages) == 2

        assert (
            reader.pages[0].extract_text() or ""
        ).strip()

        assert not (
            reader.pages[1].extract_text() or ""
        ).strip()

        assert len(reader.pages[1].images) > 0


# ==========================================
# 5. FIELD COMPARISON
# ==========================================

def verify_fields(actual, expected):
    """Compare all validated extracted fields."""

    actual_fields = actual.model_dump()
    expected_fields = expected.model_dump()

    differences = []

    for field, expected_value in expected_fields.items():

        actual_value = actual_fields[field]

        if actual_value != expected_value:

            differences.append(
                f"{field}: expected {expected_value!r}, "
                f"received {actual_value!r}"
            )

    if differences:
        raise AssertionError("\n".join(differences))

    return len(expected_fields)


# ==========================================
# 6. BUILD INTEGRATION TEST CASES
# ==========================================

def build_cases(temp: Path):

    cases = []

    # Four digital invoices.

    for case in INVOICE_CASES:

        cases.append({
            **case,
            "name": f"Digital - {case['filename']}",
            "path": DIGITAL_INVOICES / case["filename"],
            "route": ProcessingRoute.INVOICE,
            "method": ExtractionMethod.DIGITAL_TEXT
        })

    # Four scanned invoices.

    for case in INVOICE_CASES:

        cases.append({
            **case,
            "name": f"Scanned - {case['filename']}",
            "path": (
                SCANNED_INVOICES
                / f"scanned_{case['filename']}"
            ),
            "route": ProcessingRoute.INVOICE,
            "method": ExtractionMethod.OCR,
            "review": True
        })

    # One hybrid invoice.

    hybrid_path = temp / "hybrid_invoice.pdf"

    create_hybrid_pdf(hybrid_path)

    cases.append({
        **INVOICE_CASES[3],
        "name": "Hybrid multipage invoice",
        "path": hybrid_path,
        "route": ProcessingRoute.INVOICE,
        "method": ExtractionMethod.HYBRID,
        "review": True
    })

    # One complete digital receipt.

    receipt_path = temp / "complete_receipt.pdf"

    create_text_pdf(
        receipt_path,
        COMPLETE_RECEIPT_LINES
    )

    cases.append({
        "name": "Complete digital receipt",
        "path": receipt_path,
        "route": ProcessingRoute.RECEIPT,
        "method": ExtractionMethod.DIGITAL_TEXT,
        "expected": COMPLETE_RECEIPT_EXPECTED,
        "status": VerificationStatus.BALANCED,
        "review": False
    })

    # One scanned version of the complete receipt.

    scanned_receipt_path = temp / "scanned_receipt.pdf"

    create_scanned_pdf(
        receipt_path,
        scanned_receipt_path
    )

    cases.append({
        "name": "Complete scanned receipt",
        "path": scanned_receipt_path,
        "route": ProcessingRoute.RECEIPT,
        "method": ExtractionMethod.OCR,
        "expected": COMPLETE_RECEIPT_EXPECTED,
        "status": VerificationStatus.BALANCED,
        "review": True
    })

    # One incomplete digital receipt.

    incomplete_path = temp / "incomplete_receipt.pdf"

    create_text_pdf(
        incomplete_path,
        INCOMPLETE_RECEIPT_LINES
    )

    cases.append({
        "name": "Incomplete digital receipt",
        "path": incomplete_path,
        "route": ProcessingRoute.RECEIPT,
        "method": ExtractionMethod.DIGITAL_TEXT,
        "expected": INCOMPLETE_RECEIPT_EXPECTED,
        "status": VerificationStatus.INCOMPLETE,
        "review": True
    })

    # One unsupported document.

    unsupported_path = temp / "employment_letter.pdf"

    create_text_pdf(
        unsupported_path,
        [
            "EMPLOYMENT CONFIRMATION",
            "Employee: Example Person",
            "Position: Software Engineer",
            "Monthly Salary: INR 45000",
            "This letter confirms employment."
        ]
    )

    cases.append({
        "name": "Unsupported employment letter",
        "path": unsupported_path,
        "route": ProcessingRoute.UNSUPPORTED,
        "method": ExtractionMethod.DIGITAL_TEXT,
        "review": True
    })

    # One ambiguous document.

    ambiguous_path = temp / "partial_document.pdf"

    create_text_pdf(
        ambiguous_path,
        [
            "Date: 28 November 2026",
            "Reference: P-829",
            "Description: Professional services",
            "Amount: 12000.00",
            "Remaining document unavailable."
        ]
    )

    cases.append({
        "name": "Ambiguous partial document",
        "path": ambiguous_path,
        "route": ProcessingRoute.MANUAL_REVIEW,
        "method": ExtractionMethod.DIGITAL_TEXT,
        "review": True
    })

    return cases


# ==========================================
# 7. EXECUTE ONE REAL DOCUMENT TEST
# ==========================================

def run_case(router: DocumentRouter, case: dict):

    # Monitor real service calls without
    # replacing their actual implementation.

    with (
        patch.object(
            router.document_extractor,
            "extract",
            wraps=router.document_extractor.extract
        ) as extraction_call,

        patch.object(
            router.invoice_pipeline,
            "process",
            wraps=router.invoice_pipeline.process
        ) as invoice_call,

        patch.object(
            router.receipt_pipeline,
            "process",
            wraps=router.receipt_pipeline.process
        ) as receipt_call
    ):

        result = router.process(case["path"])

        print(
            "AI Category:",
            result.classification.document_type.value
        )

        print("Processing Route:", result.route.value)

        print(
            "Extraction Method:",
            result.document.extraction_method.value
        )

        print("Pages:", result.document.page_count)
        print("OCR Pages:", result.document.ocr_page_count)
        print("Requires Review:", result.requires_review)
        print("Review Reasons:", result.review_reasons)

        print(
            "Classification Evidence:",
            result.classification.evidence
        )

        print(
            "Processing Time:",
            result.total_processing_time_seconds,
            "seconds"
        )

        # Verify that PDF extraction ran only once.

        extraction_call.assert_called_once_with(
            case["path"],
            language="eng"
        )

        assert result.route == case["route"], (
            f"Expected route {case['route'].value}, "
            f"received {result.route.value}"
        )

        assert (
            result.document.extraction_method
            == case["method"]
        )

        assert result.requires_review is case["review"], (
            f"Expected review={case['review']}, "
            f"received review={result.requires_review}"
        )

        correct_fields = 0

        # Verify invoice processing.

        if result.route == ProcessingRoute.INVOICE:

            invoice_call.assert_called_once_with(
                result.document.full_text
            )

            receipt_call.assert_not_called()

            assert result.invoice_result is not None
            assert result.receipt_result is None

            assert (
                result.classification.document_type
                == DocumentType.INVOICE
            )

            actual = result.invoice_result.invoice

            expected = InvoiceData.model_validate(
                case["expected"]
            )

            print(
                "Invoice Data:",
                actual.model_dump_json(indent=4)
            )

            correct_fields = verify_fields(
                actual,
                expected
            )

            financial = (
                result.invoice_result.financial_validation
            )

            print("Financial Status:", financial.status.value)

            assert financial.status == case["status"]

        # Verify receipt processing.

        elif result.route == ProcessingRoute.RECEIPT:

            receipt_call.assert_called_once_with(
                result.document.full_text
            )

            invoice_call.assert_not_called()

            assert result.receipt_result is not None
            assert result.invoice_result is None

            assert (
                result.classification.document_type
                == DocumentType.RECEIPT
            )

            actual = result.receipt_result.receipt

            expected = ReceiptData.model_validate(
                case["expected"]
            )

            print(
                "Receipt Data:",
                actual.model_dump_json(indent=4)
            )

            correct_fields = verify_fields(
                actual,
                expected
            )

            financial = (
                result.receipt_result.financial_validation
            )

            print("Financial Status:", financial.status.value)

            assert financial.status == case["status"]

        # Blocked and unsupported documents must
        # never enter a financial processing pipeline.

        else:

            invoice_call.assert_not_called()
            receipt_call.assert_not_called()

            assert result.invoice_result is None
            assert result.receipt_result is None
            assert result.requires_review is True

        # Mandatory manual review for OCR documents.

        if result.document.ocr_page_count > 0:

            assert result.requires_review is True

            assert any(
                "OCR-derived text" in reason
                for reason in result.review_reasons
            )

        print("Correct Financial Fields:", correct_fields)
        print("Single PDF Extraction: PASSED")
        print("Pipeline Selection: PASSED")

        return {
            "fields": correct_fields,
            "time": result.total_processing_time_seconds,
            "method": result.document.extraction_method.value,
            "route": result.route.value
        }


# ==========================================
# 8. MAIN TEST RUNNER
# ==========================================

def main():

    print("=" * 70)
    print("DOCUFLOW AI - END-TO-END DOCUMENT ROUTING TEST")
    print("=" * 70)

    router = DocumentRouter()

    passed = []
    failures = []

    started = time.perf_counter()

    # Temporary PDFs are automatically cleaned up.

    with TemporaryDirectory(
        prefix="docuflow_routing_"
    ) as directory:

        temp = Path(directory)

        print("\nPreparing PDF fixtures...")

        cases = build_cases(temp)

        assert len(cases) == 14

        assert all(
            case["path"].is_file()
            for case in cases
        )

        expected_fields = sum(
            len(case.get("expected", {}))
            for case in cases
        )

        assert expected_fields == 87

        print("PDF Fixture Preparation: PASSED")
        print("Total Documents:", len(cases))
        print("Expected Financial Fields:", expected_fields)

        # Run every integration test.
        # Continue even when an individual test fails.

        for number, case in enumerate(cases, start=1):

            print("\n" + "=" * 70)

            print(
                f"TEST {number}/{len(cases)}: "
                f"{case['name']}"
            )

            print("=" * 70)

            try:

                metrics = run_case(router, case)

            except Exception as exc:

                failures.append({
                    "name": case["name"],
                    "error": (
                        f"{type(exc).__name__}: {exc}"
                    )
                })

                print("RESULT: FAILED")

                print(
                    "Error:",
                    f"{type(exc).__name__}: {exc}"
                )

            else:

                passed.append(metrics)

                print("RESULT: PASSED")

    elapsed = time.perf_counter() - started

    # ======================================
    # FINAL SUMMARY
    # ======================================

    print("\n" + "=" * 70)
    print("END-TO-END DOCUMENT ROUTING TEST SUMMARY")
    print("=" * 70)

    print("Documents Tested:", len(cases))

    print(
        f"Tests Passed: {len(passed)}/{len(cases)}"
    )

    print("Tests Failed:", len(failures))

    print(
        "End-to-End Pass Rate:",
        f"{len(passed) / len(cases) * 100:.2f}%"
    )

    print(
        "Financial Fields in Fully Passed Cases:",
        f"{sum(item['fields'] for item in passed)}"
        f"/{expected_fields}"
    )

    for method in ExtractionMethod:

        selected = [
            item for item in passed
            if item["method"] == method.value
        ]

        if selected:

            average_time = mean(
                item["time"]
                for item in selected
            )

            print(
                f"Average {method.value} Processing Time:",
                f"{average_time:.3f} seconds"
            )

    print(
        f"Total Test Time: {elapsed:.3f} seconds"
    )

    print(
        "Temporary Fixtures Cleaned:",
        not temp.exists()
    )

    print("\nFailed Cases:")

    if failures:

        for failure in failures:

            print(f"- {failure['name']}")
            print(f"  {failure['error']}")

    else:

        print("None")

        print(
            "\nALL 14 END-TO-END ROUTING TESTS PASSED"
        )

    print("=" * 70)

    assert not failures, (
        "One or more end-to-end document tests failed."
    )


if __name__ == "__main__":

    main()
