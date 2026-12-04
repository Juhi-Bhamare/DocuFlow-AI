# ==========================================
# DOCUFLOW AI - IMAGE PREPROCESSING SERVICE
# ==========================================

import time

from pathlib import Path

from PIL import Image, ImageOps


# ==========================================
# 1. PREPROCESSING CONFIGURATION
# ==========================================

MAX_IMAGE_PIXELS = 20_000_000


# ==========================================
# 2. CUSTOM EXCEPTION
# ==========================================

class ImagePreprocessingError(Exception):
    """Raised when image preprocessing fails."""

    pass


# ==========================================
# 3. IMAGE PREPROCESSING SERVICE
# ==========================================

class ImagePreprocessor:

    def preprocess(
        self,
        image: Image.Image,
        enhance_contrast: bool = True
    ) -> Image.Image:

        # ----------------------------------
        # STAGE 1: VALIDATE INPUT
        # ----------------------------------

        if not isinstance(image, Image.Image):

            raise ImagePreprocessingError(
                "Input must be a valid Pillow image."
            )

        if type(enhance_contrast) is not bool:

            raise ImagePreprocessingError(
                "Contrast enhancement must be a boolean."
            )

        width, height = image.size

        if width <= 0 or height <= 0:

            raise ImagePreprocessingError(
                "Invalid image dimensions."
            )

        if width * height > MAX_IMAGE_PIXELS:

            raise ImagePreprocessingError(
                "Image exceeds the 20-million-pixel limit."
            )


        try:

            # Preserve existing resolution metadata.

            original_dpi = image.info.get("dpi")


            # ----------------------------------
            # STAGE 2: CORRECT IMAGE ORIENTATION
            # ----------------------------------

            # Correct orientation using EXIF metadata.
            # This does not modify the original image.

            with ImageOps.exif_transpose(image) as oriented:


                # ----------------------------------
                # STAGE 3: REMOVE TRANSPARENCY
                # ----------------------------------

                has_transparency = (

                    "A" in oriented.getbands()

                    or "transparency" in oriented.info

                )


                if has_transparency:

                    with oriented.convert("RGBA") as rgba:


                        # Create a white background.

                        with Image.new(

                            "RGBA",

                            rgba.size,

                            (255, 255, 255, 255)

                        ) as background:


                            # Combine transparent pixels
                            # with the white background.

                            background.alpha_composite(
                                rgba
                            )


                            # Convert directly to grayscale.

                            grayscale = background.convert(
                                "L"
                            )


                else:

                    # Convert ordinary images to grayscale.

                    grayscale = oriented.convert("L")


            # ----------------------------------
            # STAGE 4: ENHANCE CONTRAST
            # ----------------------------------

            with grayscale:

                if enhance_contrast:

                    processed_image = ImageOps.autocontrast(

                        grayscale,

                        cutoff=0

                    )

                else:

                    processed_image = grayscale.copy()


            # ----------------------------------
            # STAGE 5: PRESERVE DPI METADATA
            # ----------------------------------

            if original_dpi is not None:

                processed_image.info["dpi"] = original_dpi


            # ----------------------------------
            # STAGE 6: RETURN PROCESSED IMAGE
            # ----------------------------------

            return processed_image


        except (OSError, ValueError, TypeError) as exc:

            raise ImagePreprocessingError(
                "Unable to preprocess the image."
            ) from exc


# ==========================================
# 4. IMAGE INFORMATION HELPER
# ==========================================

def display_image_information(
    image: Image.Image,
    label: str
):

    print(f"\n{label}")

    print(f"Dimensions: {image.size}")

    print(f"Mode: {image.mode}")

    print(f"DPI: {image.info.get('dpi')}")


    # Display pixel range for grayscale images.

    if image.mode == "L":

        darkest, lightest = image.getextrema()

        print(
            f"Pixel Range: {darkest} to {lightest}"
        )


# ==========================================
# 5. STANDALONE PREPROCESSING TESTS
# ==========================================

if __name__ == "__main__":

    from .pdf_renderer import PDFRenderer


    print("=" * 60)

    print("DOCUFLOW AI - IMAGE PREPROCESSING SERVICE TEST")

    print("=" * 60)


    preprocessor = ImagePreprocessor()

    renderer = PDFRenderer()


    PROJECT_ROOT = (
        Path(__file__).resolve().parents[3]
    )

    SCANNED_DIRECTORY = (
        PROJECT_ROOT
        / "tests"
        / "fixtures"
        / "scanned_invoices"
    )


    # --------------------------------------
    # TEST 1: SCANNED PDF IMAGE
    # --------------------------------------

    print("\n===== TEST 1: SCANNED INVOICE =====")


    with renderer.render_page(

        SCANNED_DIRECTORY
        / "scanned_balanced_invoice.pdf",

        page_number=1,

        dpi=300

    ) as original_image:


        display_image_information(

            original_image,

            "Original Image"

        )


        start_time = time.perf_counter()


        with preprocessor.preprocess(

            original_image

        ) as processed_image:


            elapsed_time = (
                time.perf_counter() - start_time
            )


            display_image_information(

                processed_image,

                "Preprocessed Image"

            )


            assert processed_image.mode == "L"

            assert processed_image.size == original_image.size

            assert processed_image.info["dpi"] == (300, 300)

            assert original_image.mode == "RGB"

            assert processed_image.getextrema() == (0, 255)


            print(
                f"\nPreprocessing Time: "
                f"{elapsed_time:.3f} seconds"
            )


    print("TEST 1: PASSED")


    # --------------------------------------
    # TEST 2: ORIGINAL IMAGE PRESERVATION
    # --------------------------------------

    print("\n===== TEST 2: ORIGINAL IMAGE PRESERVATION =====")


    with Image.new(

        "RGB",

        (100, 100),

        color=(120, 150, 180)

    ) as original_image:


        original_bytes = original_image.tobytes()


        with preprocessor.preprocess(

            original_image

        ) as processed_image:


            assert original_image.mode == "RGB"

            assert original_image.tobytes() == original_bytes

            assert processed_image.mode == "L"

            assert processed_image is not original_image


    print("Original image remained unchanged.")

    print("TEST 2: PASSED")


    # --------------------------------------
    # TEST 3: LOW CONTRAST IMAGE
    # --------------------------------------

    print("\n===== TEST 3: CONTRAST ENHANCEMENT =====")


    with Image.new(

        "L",

        (100, 100),

        color=160

    ) as low_contrast_image:


        # Create a darker rectangular region.

        low_contrast_image.paste(

            120,

            (20, 20, 80, 80)

        )


        original_range = (
            low_contrast_image.getextrema()
        )


        with preprocessor.preprocess(

            low_contrast_image

        ) as enhanced_image:


            enhanced_range = (
                enhanced_image.getextrema()
            )


            print(
                f"Original Pixel Range: {original_range}"
            )

            print(
                f"Enhanced Pixel Range: {enhanced_range}"
            )


            assert original_range == (120, 160)

            assert enhanced_range == (0, 255)


    print("TEST 3: PASSED")


    # --------------------------------------
    # TEST 4: DISABLE CONTRAST ENHANCEMENT
    # --------------------------------------

    print("\n===== TEST 4: CONTRAST DISABLED =====")


    with Image.new(

        "L",

        (100, 100),

        color=160

    ) as image:


        image.paste(

            120,

            (20, 20, 80, 80)

        )


        with preprocessor.preprocess(

            image,

            enhance_contrast=False

        ) as processed_image:


            assert processed_image.getextrema() == (
                120, 160
            )


            print(
                "Original contrast preserved:",
                processed_image.getextrema()
            )


    print("TEST 4: PASSED")


    # --------------------------------------
    # TEST 5: TRANSPARENT IMAGE
    # --------------------------------------

    print("\n===== TEST 5: TRANSPARENCY REMOVAL =====")


    with Image.new(

        "RGBA",

        (100, 100),

        (0, 0, 0, 0)

    ) as transparent_image:


        # Add an opaque black rectangle.

        transparent_image.paste(

            (0, 0, 0, 255),

            (20, 20, 80, 80)

        )


        with preprocessor.preprocess(

            transparent_image

        ) as processed_image:


            assert processed_image.mode == "L"

            assert processed_image.getpixel((0, 0)) == 255

            assert processed_image.getpixel((50, 50)) == 0


            print("Transparent background converted to white.")

            print("Opaque black content preserved.")


    print("TEST 5: PASSED")


    # --------------------------------------
    # TEST 6: UNIFORM WHITE IMAGE
    # --------------------------------------

    print("\n===== TEST 6: UNIFORM WHITE IMAGE =====")


    with Image.new(

        "RGB",

        (100, 100),

        "white"

    ) as blank_image:


        with preprocessor.preprocess(

            blank_image

        ) as processed_image:


            assert processed_image.getextrema() == (
                255, 255
            )


            print("Blank white image safely preserved.")


    print("TEST 6: PASSED")


    # --------------------------------------
    # TEST 7: INVALID INPUT
    # --------------------------------------

    print("\n===== TEST 7: INVALID INPUT =====")


    try:

        preprocessor.preprocess("not_an_image")


    except ImagePreprocessingError as exc:

        print(f"Correctly rejected: {exc}")


    else:

        raise AssertionError(
            "Invalid input was incorrectly accepted."
        )


    print("TEST 7: PASSED")


    # --------------------------------------
    # TEST 8: OVERSIZED IMAGE
    # --------------------------------------

    print("\n===== TEST 8: OVERSIZED IMAGE =====")


    with Image.new(

        "L",

        (5000, 4001),

        color=255

    ) as oversized_image:


        try:

            preprocessor.preprocess(
                oversized_image
            )


        except ImagePreprocessingError as exc:

            assert "pixel limit" in str(exc)

            print(f"Correctly rejected: {exc}")


        else:

            raise AssertionError(
                "Oversized image was incorrectly accepted."
            )


    print("TEST 8: PASSED")


    # --------------------------------------
    # TEST 9: EXIF ORIENTATION
    # --------------------------------------

    print("\n===== TEST 9: EXIF ORIENTATION =====")


    with Image.new(

        "RGB",

        (120, 80),

        "white"

    ) as image:


        # EXIF tag 274 represents image orientation.
        # Value 6 represents a 90-degree clockwise
        # rotation required for correct display.

        image.getexif()[274] = 6


        with preprocessor.preprocess(

            image

        ) as processed_image:


            assert processed_image.size == (80, 120)

            assert image.size == (120, 80)


            print("Original Dimensions:", image.size)

            print(
                "Corrected Dimensions:",
                processed_image.size
            )


    print("TEST 9: PASSED")


    # --------------------------------------
    # FINAL TEST SUMMARY
    # --------------------------------------

    print("\n" + "=" * 60)

    print("ALL 9 IMAGE PREPROCESSING SERVICE TESTS PASSED")

    print("=" * 60)
