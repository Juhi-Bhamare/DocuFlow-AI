# ==========================================
# DOCUFLOW AI - PDF RENDERING SERVICE
# ==========================================

import math
import time

from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium

from PIL import Image


# ==========================================
# 1. RENDERING CONFIGURATION
# ==========================================

DEFAULT_DPI = 300

MIN_DPI = 72

MAX_DPI = 300

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024

MAX_PAGE_COUNT = 20

MAX_IMAGE_PIXELS = 20_000_000


# ==========================================
# 2. CUSTOM EXCEPTION
# ==========================================

class PDFRenderingError(Exception):
    """Raised when a PDF page cannot be rendered."""

    pass


# ==========================================
# 3. PDF RENDERING SERVICE
# ==========================================

class PDFRenderer:

    def render_page(
        self,
        file_path: str | Path,
        page_number: int = 1,
        dpi: int = DEFAULT_DPI
    ) -> Image.Image:

        path = Path(file_path)


        # ----------------------------------
        # STAGE 1: VALIDATE INPUTS
        # ----------------------------------

        if not path.is_file():

            raise PDFRenderingError(
                f"PDF file not found: {path.name}"
            )

        if path.suffix.lower() != ".pdf":

            raise PDFRenderingError(
                "Only PDF files are supported."
            )

        if type(page_number) is not int:

            raise PDFRenderingError(
                "Page number must be an integer."
            )

        if page_number < 1:

            raise PDFRenderingError(
                "Page numbering starts at 1."
            )

        if type(dpi) is not int:

            raise PDFRenderingError(
                "Rendering DPI must be an integer."
            )

        if not MIN_DPI <= dpi <= MAX_DPI:

            raise PDFRenderingError(
                f"DPI must be between "
                f"{MIN_DPI} and {MAX_DPI}."
            )


        # ----------------------------------
        # STAGE 2: VALIDATE FILE SIZE
        # ----------------------------------

        try:

            file_size = path.stat().st_size

            if file_size == 0:

                raise PDFRenderingError(
                    "The PDF file is empty."
                )

            if file_size > MAX_FILE_SIZE_BYTES:

                raise PDFRenderingError(
                    "PDF exceeds the 10 MiB limit."
                )


            # ----------------------------------
            # STAGE 3: OPEN PDF DOCUMENT
            # ----------------------------------

            with pdfium.PdfDocument(
                str(path)
            ) as document:

                page_count = len(document)

                if page_count == 0:

                    raise PDFRenderingError(
                        "The PDF contains no pages."
                    )

                if page_count > MAX_PAGE_COUNT:

                    raise PDFRenderingError(
                        "PDF exceeds the 20-page limit."
                    )

                if page_number > page_count:

                    raise PDFRenderingError(
                        f"Page {page_number} does not exist. "
                        f"Document contains {page_count} pages."
                    )


                # ----------------------------------
                # STAGE 4: SELECT PDF PAGE
                # ----------------------------------

                # Python uses zero-based indexing.
                # Our public method uses one-based numbering.

                page_index = page_number - 1

                page = document[page_index]

                try:

                    # Calculate the rendering scale.

                    scale = dpi / 72

                    page_width, page_height = page.get_size()


                    # Reject invalid page dimensions.

                    if (
                        not math.isfinite(page_width)
                        or not math.isfinite(page_height)
                        or page_width <= 0
                        or page_height <= 0
                    ):

                        raise PDFRenderingError(
                            "Invalid PDF page dimensions."
                        )


                    # ----------------------------------
                    # STAGE 5: CHECK IMAGE SIZE
                    # ----------------------------------

                    estimated_width = math.ceil(
                        page_width * scale
                    )

                    estimated_height = math.ceil(
                        page_height * scale
                    )

                    estimated_pixels = (
                        estimated_width
                        * estimated_height
                    )

                    if estimated_pixels > MAX_IMAGE_PIXELS:

                        raise PDFRenderingError(
                            "Rendered page exceeds the "
                            "20-million-pixel limit."
                        )


                    # ----------------------------------
                    # STAGE 6: RENDER PAGE
                    # ----------------------------------

                    bitmap = page.render(
                        scale=scale
                    )

                    try:

                        # Convert native bitmap into
                        # a Pillow image.

                        with bitmap.to_pil() as image:

                            # Create an independent RGB
                            # image before closing bitmap.

                            rgb_image = image.convert(
                                "RGB"
                            )

                            # Store rendering resolution.

                            rgb_image.info["dpi"] = (
                                dpi,
                                dpi
                            )


                    finally:

                        # Release the native bitmap.

                        bitmap.close()


                finally:

                    # Release the native PDF page.

                    page.close()


            # ----------------------------------
            # STAGE 7: RETURN THE IMAGE
            # ----------------------------------

            # The returned Pillow image is independent
            # of the closed PDFium resources.

            return rgb_image


        except (
            pdfium.PdfiumError,
            OSError,
            ValueError,
            OverflowError
        ) as exc:

            raise PDFRenderingError(
                f"Unable to render PDF page: {path.name}"
            ) from exc


# ==========================================
# 4. STANDALONE TEST HELPER
# ==========================================

def verify_rendered_image(
    renderer: PDFRenderer,
    file_path: Path,
    page_number: int,
    dpi: int = DEFAULT_DPI
):

    start_time = time.perf_counter()

    with renderer.render_page(

        file_path=file_path,

        page_number=page_number,

        dpi=dpi

    ) as image:

        width, height = image.size

        print(f"Filename: {file_path.name}")

        print(f"Page Number: {page_number}")

        print(f"Rendering DPI: {dpi}")

        print(f"Image Dimensions: {image.size}")

        print(f"Image Mode: {image.mode}")

        print(f"Total Pixels: {width * height:,}")


        # Validate image format and size.

        assert image.mode == "RGB"

        assert width > 0

        assert height > 0

        assert width * height <= MAX_IMAGE_PIXELS

        assert image.info["dpi"] == (dpi, dpi)


        # Verify visible content.

        with image.convert("L") as grayscale:

            darkest, lightest = grayscale.getextrema()

            assert darkest < lightest

            print(
                f"Pixel Range: "
                f"{darkest} to {lightest}"
            )


    elapsed_time = (
        time.perf_counter() - start_time
    )

    print(
        f"Processing Time: {elapsed_time:.3f} seconds"
    )

    return width, height


# ==========================================
# 5. STANDALONE RENDERING TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 60)

    print("DOCUFLOW AI - PDF RENDERING SERVICE TEST")

    print("=" * 60)


    renderer = PDFRenderer()


    # Locate the project root.

    PROJECT_ROOT = (
        Path(__file__).resolve().parents[3]
    )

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
    # TEST 1: DIGITAL PDF RENDERING
    # --------------------------------------

    print("\n===== TEST 1: DIGITAL PDF =====")

    width, height = verify_rendered_image(

        renderer,

        DIGITAL_DIRECTORY / "balanced_invoice.pdf",

        page_number=1

    )

    assert 2480 <= width <= 2482

    assert 3507 <= height <= 3509

    print("TEST 1: PASSED")


    # --------------------------------------
    # TEST 2: SCANNED PDF RENDERING
    # --------------------------------------

    print("\n===== TEST 2: SCANNED PDF =====")

    width, height = verify_rendered_image(

        renderer,

        SCANNED_DIRECTORY / "scanned_balanced_invoice.pdf",

        page_number=1

    )

    assert 2480 <= width <= 2482

    assert 3507 <= height <= 3509

    print("TEST 2: PASSED")


    # --------------------------------------
    # TEST 3: MULTIPAGE PDF RENDERING
    # --------------------------------------

    print("\n===== TEST 3: MULTIPAGE SCANNED PDF =====")

    verify_rendered_image(

        renderer,

        SCANNED_DIRECTORY / "scanned_multipage_invoice.pdf",

        page_number=2

    )

    print("TEST 3: PASSED")


    # --------------------------------------
    # TEST 4: LOWER DPI RENDERING
    # --------------------------------------

    print("\n===== TEST 4: 150 DPI RENDERING =====")

    width, height = verify_rendered_image(

        renderer,

        DIGITAL_DIRECTORY / "balanced_invoice.pdf",

        page_number=1,

        dpi=150

    )

    assert 1240 <= width <= 1242

    assert 1753 <= height <= 1755

    print("TEST 4: PASSED")


    # --------------------------------------
    # TEST 5: INVALID PAGE NUMBER
    # --------------------------------------

    print("\n===== TEST 5: INVALID PAGE NUMBER =====")

    try:

        renderer.render_page(

            DIGITAL_DIRECTORY / "balanced_invoice.pdf",

            page_number=5

        )

    except PDFRenderingError as exc:

        assert "does not exist" in str(exc)

        print(f"Correctly rejected: {exc}")

    else:

        raise AssertionError(
            "Invalid page number was accepted."
        )

    print("TEST 5: PASSED")


    # --------------------------------------
    # TEST 6: INVALID DPI
    # --------------------------------------

    print("\n===== TEST 6: INVALID DPI =====")

    try:

        renderer.render_page(

            DIGITAL_DIRECTORY / "balanced_invoice.pdf",

            dpi=1000

        )

    except PDFRenderingError as exc:

        assert "DPI must be between" in str(exc)

        print(f"Correctly rejected: {exc}")

    else:

        raise AssertionError(
            "Invalid rendering DPI was accepted."
        )

    print("TEST 6: PASSED")


    # --------------------------------------
    # TEST 7: MISSING PDF FILE
    # --------------------------------------

    print("\n===== TEST 7: MISSING PDF =====")

    with TemporaryDirectory() as temp_directory:

        missing_path = (
            Path(temp_directory) / "missing.pdf"
        )

        try:

            renderer.render_page(
                missing_path
            )

        except PDFRenderingError as exc:

            assert "not found" in str(exc)

            print(f"Correctly rejected: {exc}")

        else:

            raise AssertionError(
                "Missing PDF file was accepted."
            )

    print("TEST 7: PASSED")


    # --------------------------------------
    # FINAL TEST SUMMARY
    # --------------------------------------

    print("\n" + "=" * 60)

    print("ALL 7 PDF RENDERING SERVICE TESTS PASSED")

    print("=" * 60)
