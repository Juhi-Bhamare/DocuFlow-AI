# ==========================================
# DOCUFLOW AI - PDF TEXT EXTRACTION SERVICE
# ==========================================

import time

from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import BaseModel

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError


# ==========================================
# 1. PDF PROCESSING CONFIGURATION
# ==========================================

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024

MAX_PAGE_COUNT = 20


# ==========================================
# 2. CUSTOM EXCEPTION
# ==========================================

class PDFExtractionError(Exception):
    """Raised when PDF text extraction fails."""

    pass


# ==========================================
# 3. INDIVIDUAL PAGE DATA MODEL
# ==========================================

class PDFPageData(BaseModel):

    page_number: int

    text: str

    character_count: int

    requires_ocr: bool


# ==========================================
# 4. PDF EXTRACTION RESULT MODEL
# ==========================================

class PDFExtractionResult(BaseModel):

    filename: str

    file_size_bytes: int

    page_count: int

    pages: list[PDFPageData]

    full_text: str

    total_characters: int

    requires_ocr: bool

    ocr_page_numbers: list[int]

    processing_time_seconds: float


# ==========================================
# 5. PDF TEXT EXTRACTION SERVICE
# ==========================================

class PDFTextExtractor:

    def extract(
        self,
        file_path: str | Path
    ) -> PDFExtractionResult:

        start_time = time.perf_counter()

        path = Path(file_path)


        # ----------------------------------
        # STAGE 1: VALIDATE THE FILE
        # ----------------------------------

        if not path.is_file():

            raise PDFExtractionError(
                f"PDF file not found: {path.name}"
            )

        if path.suffix.lower() != ".pdf":

            raise PDFExtractionError(
                "Only PDF files are supported."
            )

        file_size = path.stat().st_size

        if file_size == 0:

            raise PDFExtractionError(
                "The PDF file is empty."
            )

        if file_size > MAX_FILE_SIZE_BYTES:

            raise PDFExtractionError(
                "PDF exceeds the maximum "
                "allowed file size of 10 MiB."
            )


        # Prepare collections for extracted pages.

        extracted_pages = []

        combined_text = []

        ocr_page_numbers = []

        total_characters = 0


        # ----------------------------------
        # STAGE 2: OPEN THE PDF
        # ----------------------------------

        try:

            with path.open("rb") as pdf_file:

                reader = PdfReader(pdf_file)


                # Reject encrypted documents.

                if reader.is_encrypted:

                    raise PDFExtractionError(
                        "Encrypted PDFs are not "
                        "currently supported."
                    )


                # Check document page count.

                page_count = len(reader.pages)

                if page_count == 0:

                    raise PDFExtractionError(
                        "The PDF contains no pages."
                    )

                if page_count > MAX_PAGE_COUNT:

                    raise PDFExtractionError(
                        "PDF exceeds the maximum "
                        "allowed page count of 20."
                    )


                # ----------------------------------
                # STAGE 3: EXTRACT EVERY PAGE
                # ----------------------------------

                for page_number, page in enumerate(
                    reader.pages,
                    start=1
                ):

                    # Extract and clean digital text.

                    page_text = (
                        page.extract_text() or ""
                    ).strip()

                    character_count = len(page_text)


                    # Empty pages may require OCR.

                    requires_ocr = not bool(page_text)

                    if requires_ocr:

                        ocr_page_numbers.append(
                            page_number
                        )


                    # Store individual page information.

                    page_data = PDFPageData(

                        page_number=page_number,

                        text=page_text,

                        character_count=character_count,

                        requires_ocr=requires_ocr

                    )

                    extracted_pages.append(
                        page_data
                    )

                    total_characters += character_count


                    # Preserve page boundaries in
                    # the combined document text.

                    if page_text:

                        combined_text.append(
                            f"[PAGE {page_number}]\n"
                            f"{page_text}"
                        )


        except (PdfReadError, OSError, ValueError) as exc:

            raise PDFExtractionError(
                "Unable to read the PDF document."
            ) from exc


        # ----------------------------------
        # STAGE 4: COMBINE EXTRACTED TEXT
        # ----------------------------------

        full_text = "\n\n".join(
            combined_text
        )


        # ----------------------------------
        # STAGE 5: CALCULATE PROCESSING TIME
        # ----------------------------------

        elapsed_time = (
            time.perf_counter() - start_time
        )


        # ----------------------------------
        # STAGE 6: RETURN EXTRACTION RESULT
        # ----------------------------------

        return PDFExtractionResult(

            filename=path.name,

            file_size_bytes=file_size,

            page_count=page_count,

            pages=extracted_pages,

            full_text=full_text,

            total_characters=total_characters,

            requires_ocr=bool(ocr_page_numbers),

            ocr_page_numbers=ocr_page_numbers,

            processing_time_seconds=round(
                elapsed_time, 4
            )

        )


# ==========================================
# 6. DISPLAY EXTRACTION RESULTS
# ==========================================

def display_result(
    result: PDFExtractionResult
):

    print(f"\nFilename: {result.filename}")

    print(f"Pages: {result.page_count}")

    print(f"File Size: {result.file_size_bytes} bytes")

    print(f"Characters: {result.total_characters}")

    print(f"OCR Required: {result.requires_ocr}")

    print(f"OCR Pages: {result.ocr_page_numbers}")

    print(
        "Processing Time: "
        f"{result.processing_time_seconds} seconds"
    )

    print("\n===== EXTRACTED TEXT =====")

    print(result.full_text)


# ==========================================
# 7. STANDALONE EXTRACTION TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 55)
    print("DOCUFLOW AI - PDF TEXT EXTRACTION TEST")
    print("=" * 55)

    extractor = PDFTextExtractor()


    # Locate the project root automatically.

    PROJECT_ROOT = (
        Path(__file__).resolve().parents[3]
    )

    FIXTURE_DIRECTORY = (
        PROJECT_ROOT
        / "tests"
        / "fixtures"
        / "invoices"
    )


    # --------------------------------------
    # TEST 1: BALANCED INVOICE
    # --------------------------------------

    print("\n===== TEST 1: BALANCED PDF =====")

    result = extractor.extract(
        FIXTURE_DIRECTORY / "balanced_invoice.pdf"
    )

    display_result(result)

    assert result.page_count == 1

    assert "INV-PDF-001" in result.full_text

    assert "ABC Technologies" in result.full_text

    assert "11,800.00" in result.full_text

    assert result.requires_ocr is False

    print("\nTEST 1: PASSED")


    # --------------------------------------
    # TEST 2: MISMATCH INVOICE
    # --------------------------------------

    print("\n===== TEST 2: MISMATCH PDF =====")

    result = extractor.extract(
        FIXTURE_DIRECTORY / "mismatch_invoice.pdf"
    )

    display_result(result)

    assert result.page_count == 1

    assert "INV-PDF-002" in result.full_text

    assert "12,000.00" in result.full_text

    assert result.requires_ocr is False

    print("\nTEST 2: PASSED")


    # --------------------------------------
    # TEST 3: INCOMPLETE INVOICE
    # --------------------------------------

    print("\n===== TEST 3: INCOMPLETE PDF =====")

    result = extractor.extract(
        FIXTURE_DIRECTORY / "incomplete_invoice.pdf"
    )

    display_result(result)

    assert result.page_count == 1

    assert "INV-PDF-003" in result.full_text

    assert "5,000.00" in result.full_text

    assert "Invoice Date:" not in result.full_text

    assert "Subtotal:" not in result.full_text

    assert "GST (18%):" not in result.full_text

    assert result.requires_ocr is False

    print("\nTEST 3: PASSED")


    # --------------------------------------
    # TEST 4: MULTIPAGE INVOICE
    # --------------------------------------

    print("\n===== TEST 4: MULTIPAGE PDF =====")

    result = extractor.extract(
        FIXTURE_DIRECTORY / "multipage_invoice.pdf"
    )

    display_result(result)

    assert result.page_count == 2

    assert len(result.pages) == 2

    assert "[PAGE 1]" in result.full_text

    assert "[PAGE 2]" in result.full_text

    assert "INV-PDF-004" in result.pages[0].text

    assert "23,600.00" in result.pages[1].text

    assert result.requires_ocr is False

    print("\nTEST 4: PASSED")


    # --------------------------------------
    # TEST 5: MISSING PDF FILE
    # --------------------------------------

    print("\n===== TEST 5: MISSING FILE =====")

    with TemporaryDirectory() as temp_directory:

        missing_path = (
            Path(temp_directory) / "missing.pdf"
        )

        try:

            extractor.extract(missing_path)

        except PDFExtractionError:

            print("Missing PDF correctly rejected.")

        else:

            raise AssertionError(
                "Missing file was incorrectly accepted."
            )

    print("TEST 5: PASSED")


    # --------------------------------------
    # TEST 6: NON-PDF FILE
    # --------------------------------------

    print("\n===== TEST 6: NON-PDF FILE =====")

    with TemporaryDirectory() as temp_directory:

        text_path = (
            Path(temp_directory) / "sample.txt"
        )

        text_path.write_text(
            "This is not a PDF document.",
            encoding="utf-8"
        )

        try:

            extractor.extract(text_path)

        except PDFExtractionError:

            print("Non-PDF file correctly rejected.")

        else:

            raise AssertionError(
                "Non-PDF file was incorrectly accepted."
            )

    print("TEST 6: PASSED")


    # --------------------------------------
    # TEST 7: PDF WITHOUT DIGITAL TEXT
    # --------------------------------------

    print("\n===== TEST 7: EMPTY TEXT PAGE =====")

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

        result = extractor.extract(
            blank_pdf_path
        )

        assert result.page_count == 1

        assert result.total_characters == 0

        assert result.full_text == ""

        assert result.requires_ocr is True

        assert result.ocr_page_numbers == [1]

        print("Page without digital text detected.")

        print("OCR Required:", result.requires_ocr)

        print("OCR Pages:", result.ocr_page_numbers)

    print("TEST 7: PASSED")


    # --------------------------------------
    # FINAL TEST SUMMARY
    # --------------------------------------

    print("\n" + "=" * 55)

    print("ALL 7 PDF TEXT EXTRACTION TESTS PASSED")

    print("=" * 55)
