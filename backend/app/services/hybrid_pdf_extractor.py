# ==========================================
# DOCUFLOW AI - HYBRID PDF EXTRACTION SERVICE
# ==========================================

import time

from enum import Enum
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pydantic import BaseModel
from pypdf import PdfReader, PdfWriter

from .pdf_text_extractor import (
    PDFTextExtractor,
    PDFExtractionError
)

from .pdf_renderer import (
    PDFRenderer,
    PDFRenderingError
)

from .image_preprocessor import (
    ImagePreprocessor,
    ImagePreprocessingError
)

from .ocr_extractor import (
    OCRExtractor,
    OCRExtractionResult,
    OCRExtractionError
)


# ==========================================
# 1. CONFIGURATION
# ==========================================

DEFAULT_LANGUAGE = "eng"
DEFAULT_DPI = 300
DEFAULT_PSM = 6

# All OCR-derived information must be reviewed
# before being treated as verified financial data.

OCR_REVIEW_REASON = (
    "OCR-derived text requires manual verification."
)


# ==========================================
# 2. CUSTOM EXCEPTION
# ==========================================

class HybridPDFExtractionError(Exception):
    """Raised when hybrid PDF extraction fails."""

    pass


# ==========================================
# 3. EXTRACTION METHOD ENUM
# ==========================================

class ExtractionMethod(str, Enum):

    DIGITAL_TEXT = "digital_text"
    OCR = "ocr"
    HYBRID = "hybrid"


# ==========================================
# 4. INDIVIDUAL PAGE RESULT
# ==========================================

class HybridPDFPageResult(BaseModel):

    page_number: int
    extraction_method: ExtractionMethod
    text: str
    character_count: int

    ocr_result: OCRExtractionResult | None = None

    requires_review: bool
    review_reasons: list[str]


# ==========================================
# 5. COMPLETE DOCUMENT RESULT
# ==========================================

class HybridPDFExtractionResult(BaseModel):

    filename: str
    file_size_bytes: int
    page_count: int

    extraction_method: ExtractionMethod
    pages: list[HybridPDFPageResult]

    full_text: str
    total_characters: int

    digital_page_count: int
    ocr_page_count: int

    digital_page_numbers: list[int]
    ocr_page_numbers: list[int]

    ocr_language: str | None
    mean_ocr_page_confidence: float | None
    total_ocr_time_seconds: float

    requires_review: bool
    review_reasons: list[str]

    processing_time_seconds: float


# ==========================================
# 6. HYBRID PDF EXTRACTION SERVICE
# ==========================================

class HybridPDFExtractor:

    def __init__(
        self,
        pdf_extractor: PDFTextExtractor | None = None,
        renderer: PDFRenderer | None = None,
        preprocessor: ImagePreprocessor | None = None,
        ocr_extractor: OCRExtractor | None = None
    ):

        self.pdf_extractor = (
            pdf_extractor
            if pdf_extractor is not None
            else PDFTextExtractor()
        )

        self.renderer = (
            renderer
            if renderer is not None
            else PDFRenderer()
        )

        self.preprocessor = (
            preprocessor
            if preprocessor is not None
            else ImagePreprocessor()
        )

        self.ocr_extractor = (
            ocr_extractor
            if ocr_extractor is not None
            else OCRExtractor()
        )

    def extract(
        self,
        file_path: str | Path,
        language: str = DEFAULT_LANGUAGE
    ) -> HybridPDFExtractionResult:

        start_time = time.perf_counter()

        path = Path(file_path)

        # ----------------------------------
        # STAGE 1: INSPECT DIGITAL TEXT
        # ----------------------------------

        try:

            digital_result = (
                self.pdf_extractor.extract(path)
            )

        except PDFExtractionError as exc:

            raise HybridPDFExtractionError(
                f"PDF inspection failed: {exc}"
            ) from exc

        processed_pages = []

        digital_page_numbers = []
        ocr_page_numbers = []

        ocr_confidence_scores = []

        combined_text = []
        review_reasons = []

        total_characters = 0
        total_ocr_time = 0.0

        # ----------------------------------
        # STAGE 2: PROCESS EACH PAGE
        # ----------------------------------

        for page in digital_result.pages:

            page_number = page.page_number

            # METHOD A: DIGITAL TEXT

            if not page.requires_ocr:

                page_text = page.text

                page_result = HybridPDFPageResult(
                    page_number=page_number,
                    extraction_method=(
                        ExtractionMethod.DIGITAL_TEXT
                    ),
                    text=page_text,
                    character_count=len(page_text),
                    ocr_result=None,
                    requires_review=False,
                    review_reasons=[]
                )

                digital_page_numbers.append(
                    page_number
                )

            # METHOD B: OPTICAL CHARACTER RECOGNITION

            else:

                try:

                    with self.renderer.render_page(
                        file_path=path,
                        page_number=page_number,
                        dpi=DEFAULT_DPI
                    ) as original_image:

                        with self.preprocessor.preprocess(
                            original_image
                        ) as prepared_image:

                            ocr_result = (
                                self.ocr_extractor.extract(
                                    prepared_image,
                                    language=language,
                                    psm=DEFAULT_PSM
                                )
                            )

                except (
                    PDFRenderingError,
                    ImagePreprocessingError,
                    OCRExtractionError
                ) as exc:

                    raise HybridPDFExtractionError(
                        f"OCR processing failed on "
                        f"page {page_number}: {exc}"
                    ) from exc

                page_text = ocr_result.text.strip()

                # Never silently ignore unreadable pages.

                if not page_text:

                    raise HybridPDFExtractionError(
                        f"No readable text was recognized "
                        f"on page {page_number}. "
                        "Manual inspection is required."
                    )

                # ------------------------------
                # NEW: MANDATORY OCR REVIEW
                # ------------------------------

                # Preserve the original OCR warnings.

                page_review_reasons = list(
                    ocr_result.review_reasons
                )

                # Add the mandatory verification reason
                # regardless of the confidence score.

                page_review_reasons.append(
                    OCR_REVIEW_REASON
                )

                # Remove duplicate reasons.

                page_review_reasons = list(
                    dict.fromkeys(page_review_reasons)
                )

                page_result = HybridPDFPageResult(
                    page_number=page_number,
                    extraction_method=ExtractionMethod.OCR,
                    text=page_text,
                    character_count=len(page_text),
                    ocr_result=ocr_result,
                    requires_review=True,
                    review_reasons=page_review_reasons
                )

                ocr_page_numbers.append(
                    page_number
                )

                if ocr_result.average_confidence is not None:

                    ocr_confidence_scores.append(
                        ocr_result.average_confidence
                    )

                total_ocr_time += (
                    ocr_result.processing_time_seconds
                )

                # Propagate all page-level reasons
                # to the complete document result.

                for reason in page_review_reasons:

                    review_reasons.append(
                        f"Page {page_number}: {reason}"
                    )

            # ----------------------------------
            # STAGE 3: PRESERVE PAGE RESULTS
            # ----------------------------------

            processed_pages.append(page_result)

            total_characters += (
                page_result.character_count
            )

            combined_text.append(
                f"[PAGE {page_number}]\n"
                f"{page_result.text}"
            )

        # ----------------------------------
        # STAGE 4: DETERMINE DOCUMENT METHOD
        # ----------------------------------

        if digital_page_numbers and ocr_page_numbers:

            extraction_method = ExtractionMethod.HYBRID

        elif ocr_page_numbers:

            extraction_method = ExtractionMethod.OCR

        else:

            extraction_method = ExtractionMethod.DIGITAL_TEXT

        # ----------------------------------
        # STAGE 5: COMBINE DOCUMENT TEXT
        # ----------------------------------

        full_text = "\n\n".join(combined_text)

        if not full_text.strip():

            raise HybridPDFExtractionError(
                "No usable document text was extracted."
            )

        # ----------------------------------
        # STAGE 6: CALCULATE OCR CONFIDENCE
        # ----------------------------------

        mean_ocr_confidence = None

        if ocr_confidence_scores:

            mean_ocr_confidence = round(
                sum(ocr_confidence_scores)
                / len(ocr_confidence_scores),
                2
            )

        elapsed_time = (
            time.perf_counter() - start_time
        )

        # ----------------------------------
        # STAGE 7: RETURN COMPLETE RESULT
        # ----------------------------------

        return HybridPDFExtractionResult(
            filename=digital_result.filename,
            file_size_bytes=digital_result.file_size_bytes,
            page_count=digital_result.page_count,
            extraction_method=extraction_method,
            pages=processed_pages,
            full_text=full_text,
            total_characters=total_characters,
            digital_page_count=len(digital_page_numbers),
            ocr_page_count=len(ocr_page_numbers),
            digital_page_numbers=digital_page_numbers,
            ocr_page_numbers=ocr_page_numbers,
            ocr_language=(
                language if ocr_page_numbers else None
            ),
            mean_ocr_page_confidence=mean_ocr_confidence,
            total_ocr_time_seconds=round(total_ocr_time, 3),
            requires_review=bool(review_reasons),
            review_reasons=review_reasons,
            processing_time_seconds=round(elapsed_time, 3)
        )


# ==========================================
# 7. DISPLAY EXTRACTION RESULTS
# ==========================================

def display_result(
    result: HybridPDFExtractionResult
):

    print("\nFilename:", result.filename)

    print("Total Pages:", result.page_count)

    print(
        "Extraction Method:",
        result.extraction_method.value
    )

    print("Digital Pages:", result.digital_page_numbers)

    print("OCR Pages:", result.ocr_page_numbers)

    print("Total Characters:", result.total_characters)

    print(
        "Mean OCR Page Confidence:",
        result.mean_ocr_page_confidence
    )

    print(
        "Total OCR Time:",
        result.total_ocr_time_seconds,
        "seconds"
    )

    print(
        "Total Processing Time:",
        result.processing_time_seconds,
        "seconds"
    )

    print(
        "Document Review Required:",
        result.requires_review
    )

    print("Review Reasons:", result.review_reasons)

    print("\n===== PAGE DETAILS =====")

    for page in result.pages:

        print(
            f"Page {page.page_number}: "
            f"{page.extraction_method.value}, "
            f"{page.character_count} characters"
        )

        print("Page Review Required:", page.requires_review)

        if page.ocr_result is not None:

            print(
                "Original OCR Quality Warning:",
                page.ocr_result.requires_review
            )

        print("Page Review Reasons:", page.review_reasons)

    print("\n===== COMPLETE EXTRACTED TEXT =====\n")

    print(result.full_text)


# ==========================================
# 8. VERIFY RESULT CONSISTENCY
# ==========================================

def verify_result(
    result: HybridPDFExtractionResult
):

    assert len(result.pages) == result.page_count

    assert (
        result.digital_page_count
        + result.ocr_page_count
        == result.page_count
    )

    assert (
        result.digital_page_count
        == len(result.digital_page_numbers)
    )

    assert (
        result.ocr_page_count
        == len(result.ocr_page_numbers)
    )

    assert [
        page.page_number
        for page in result.pages
    ] == list(range(1, result.page_count + 1))

    assert result.total_characters == sum(
        len(page.text)
        for page in result.pages
    )

    assert result.requires_review == bool(
        result.review_reasons
    )

    expected_full_text = "\n\n".join(
        f"[PAGE {page.page_number}]\n{page.text}"
        for page in result.pages
    )

    assert result.full_text == expected_full_text

    # Every document containing OCR pages
    # must now require manual verification.

    assert result.requires_review == (
        result.ocr_page_count > 0
    )

    for page in result.pages:

        assert page.text.strip()

        if page.extraction_method == ExtractionMethod.OCR:

            assert page.ocr_result is not None

            assert page.requires_review is True

            assert OCR_REVIEW_REASON in page.review_reasons

            # Original OCR quality warnings must survive.

            for reason in page.ocr_result.review_reasons:

                assert reason in page.review_reasons

            # All page warnings must reach document level.

            for reason in page.review_reasons:

                assert (
                    f"Page {page.page_number}: {reason}"
                    in result.review_reasons
                )

        else:

            assert page.ocr_result is None

            assert page.requires_review is False

            assert page.review_reasons == []


# ==========================================
# 9. STANDALONE REGRESSION TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 60)

    print("DOCUFLOW AI - HYBRID PDF REVIEW POLICY TEST")

    print("=" * 60)

    extractor = HybridPDFExtractor()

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

    # --------------------------------------
    # TEST 1: DIGITAL PDF
    # --------------------------------------

    print("\n===== TEST 1: DIGITAL PDF =====")

    result = extractor.extract(
        DIGITAL_DIRECTORY / "balanced_invoice.pdf"
    )

    display_result(result)
    verify_result(result)

    assert result.extraction_method == (
        ExtractionMethod.DIGITAL_TEXT
    )

    assert result.digital_page_count == 1
    assert result.ocr_page_count == 0
    assert result.mean_ocr_page_confidence is None
    assert result.total_ocr_time_seconds == 0

    assert "INV-PDF-001" in result.full_text
    assert "11,800.00" in result.full_text

    assert result.requires_review is False

    print("\nTEST 1: PASSED")

    # --------------------------------------
    # TESTS 2-5: SCANNED PDF DOCUMENTS
    # --------------------------------------

    scanned_cases = [
        (
            "scanned_balanced_invoice.pdf",
            1,
            "INV-PDF-001",
            "11,800.00"
        ),
        (
            "scanned_mismatch_invoice.pdf",
            1,
            "INV-PDF-002",
            "12,000.00"
        ),
        (
            "scanned_incomplete_invoice.pdf",
            1,
            "INV-PDF-003",
            "5,000.00"
        ),
        (
            "scanned_multipage_invoice.pdf",
            2,
            "INV-PDF-004",
            "23,600.00"
        )
    ]

    baseline_ocr_result = None

    for test_number, test_case in enumerate(
        scanned_cases,
        start=2
    ):

        filename, pages, invoice_number, total = test_case

        print(
            f"\n===== TEST {test_number}: "
            f"{filename.upper()} ====="
        )

        result = extractor.extract(
            SCANNED_DIRECTORY / filename
        )

        display_result(result)
        verify_result(result)

        assert result.extraction_method == (
            ExtractionMethod.OCR
        )

        assert result.page_count == pages
        assert result.digital_page_count == 0
        assert result.ocr_page_count == pages

        assert result.mean_ocr_page_confidence is not None

        assert invoice_number in result.full_text
        assert total in result.full_text

        assert result.requires_review is True

        if pages == 2:

            assert "23,600.00" in result.pages[1].text

        if test_number == 2:

            baseline_ocr_result = result.pages[0].ocr_result

        print(f"\nTEST {test_number}: PASSED")

    # --------------------------------------
    # TEST 6: MIXED DIGITAL AND SCANNED PDF
    # --------------------------------------

    print("\n===== TEST 6: HYBRID PDF =====")

    with TemporaryDirectory() as temp_directory:

        hybrid_path = (
            Path(temp_directory)
            / "hybrid_invoice.pdf"
        )

        digital_path = (
            DIGITAL_DIRECTORY
            / "multipage_invoice.pdf"
        )

        scanned_path = (
            SCANNED_DIRECTORY
            / "scanned_multipage_invoice.pdf"
        )

        with (
            digital_path.open("rb") as digital_file,
            scanned_path.open("rb") as scanned_file
        ):

            digital_reader = PdfReader(digital_file)
            scanned_reader = PdfReader(scanned_file)

            writer = PdfWriter()

            writer.add_page(digital_reader.pages[0])
            writer.add_page(scanned_reader.pages[1])

            with hybrid_path.open("wb") as output_file:

                writer.write(output_file)

        result = extractor.extract(hybrid_path)

        display_result(result)
        verify_result(result)

        assert result.extraction_method == (
            ExtractionMethod.HYBRID
        )

        assert result.page_count == 2

        assert result.digital_page_numbers == [1]
        assert result.ocr_page_numbers == [2]

        assert result.digital_page_count == 1
        assert result.ocr_page_count == 1

        assert "Global Software Solutions" in result.pages[0].text
        assert "23,600.00" in result.pages[1].text

        assert result.pages[0].requires_review is False
        assert result.pages[1].requires_review is True

        assert result.requires_review is True

    print("\nTEST 6: PASSED")

    # --------------------------------------
    # TEST 7: UNREADABLE PAGE
    # --------------------------------------

    print("\n===== TEST 7: UNREADABLE PAGE =====")

    with TemporaryDirectory() as temp_directory:

        unreadable_path = (
            Path(temp_directory)
            / "unreadable_invoice.pdf"
        )

        source_path = (
            DIGITAL_DIRECTORY
            / "balanced_invoice.pdf"
        )

        with source_path.open("rb") as source_file:

            reader = PdfReader(source_file)

            writer = PdfWriter()

            writer.add_page(reader.pages[0])

            writer.add_blank_page(
                width=595,
                height=842
            )

            with unreadable_path.open("wb") as output_file:

                writer.write(output_file)

        try:

            extractor.extract(unreadable_path)

        except HybridPDFExtractionError as exc:

            assert "No readable text" in str(exc)
            assert "page 2" in str(exc)

            print(f"Correctly rejected: {exc}")

        else:

            raise AssertionError(
                "Partially unreadable PDF was accepted."
            )

    print("TEST 7: PASSED")

    # --------------------------------------
    # TEST 8: MISSING FILE
    # --------------------------------------

    print("\n===== TEST 8: MISSING FILE =====")

    with TemporaryDirectory() as temp_directory:

        missing_path = (
            Path(temp_directory)
            / "missing.pdf"
        )

        try:

            extractor.extract(missing_path)

        except HybridPDFExtractionError as exc:

            assert "not found" in str(exc)

            print(f"Correctly rejected: {exc}")

        else:

            raise AssertionError(
                "Missing PDF was accepted."
            )

    print("TEST 8: PASSED")

    # --------------------------------------
    # TEST 9: PRESERVE OCR QUALITY WARNINGS
    # --------------------------------------

    print("\n===== TEST 9: OCR WARNING PRESERVATION =====")

    assert baseline_ocr_result is not None

    simulated_warning = "Simulated OCR quality warning."

    simulated_result = baseline_ocr_result.model_copy(
        update={
            "requires_review": True,
            "review_reasons": [
                simulated_warning
            ]
        }
    )

    with patch.object(
        extractor.ocr_extractor,
        "extract",
        return_value=simulated_result
    ):

        result = extractor.extract(
            SCANNED_DIRECTORY
            / "scanned_balanced_invoice.pdf"
        )

    verify_result(result)

    assert simulated_warning in result.pages[0].review_reasons

    assert OCR_REVIEW_REASON in result.pages[0].review_reasons

    assert (
        f"Page 1: {simulated_warning}"
        in result.review_reasons
    )

    assert (
        f"Page 1: {OCR_REVIEW_REASON}"
        in result.review_reasons
    )

    print("Original OCR Warning Preserved: True")

    print("Mandatory Review Warning Preserved: True")

    print("Document Review Required:", result.requires_review)

    print("Review Reasons:", result.review_reasons)

    print("TEST 9: PASSED")

    # --------------------------------------
    # FINAL TEST SUMMARY
    # --------------------------------------

    print("\n" + "=" * 60)

    print("HYBRID PDF REVIEW POLICY SUMMARY")

    print("=" * 60)

    print("Tests Passed: 9/9")

    print("Digital PDF Support: PASSED")

    print("Scanned PDF Support: PASSED")

    print("Multipage PDF Support: PASSED")

    print("Mixed PDF Support: PASSED")

    print("Mandatory OCR Review: PASSED")

    print("OCR Warning Preservation: PASSED")

    print("Unreadable Page Protection: PASSED")

    print("Missing File Protection: PASSED")

    print("\nALL 9 HYBRID PDF REVIEW POLICY TESTS PASSED")

    print("=" * 60)