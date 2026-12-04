# ==========================================
# DOCUFLOW AI - OCR SMOKE TEST
# ==========================================

import time

from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont

import pytesseract


# ==========================================
# 1. EXPECTED INVOICE INFORMATION
# ==========================================

EXPECTED_LINES = [

    "ABC TECHNOLOGIES",

    "INVOICE",

    "Invoice Number: INV-OCR-001",

    "Invoice Date: 05 December 2026",

    "Currency: INR",

    "Subtotal: 10000.00",

    "Tax: 1800.00",

    "Total: 11800.00"

]


# ==========================================
# 2. GENERATE A SYNTHETIC INVOICE IMAGE
# ==========================================

def generate_invoice_image(
    output_path: Path
):

    # Create a white image canvas.

    image = Image.new(
        mode="RGB",
        size=(1600, 1100),
        color="white"
    )


    # Create an object for drawing on the image.

    draw = ImageDraw.Draw(image)


    # Locate a standard Windows font.

    font_path = Path(
        "C:/Windows/Fonts/arial.ttf"
    )


    if not font_path.is_file():

        raise FileNotFoundError(
            "Arial font was not found."
        )


    # Load fonts with different sizes.

    heading_font = ImageFont.truetype(
        str(font_path),
        size=64
    )

    body_font = ImageFont.truetype(
        str(font_path),
        size=46
    )


    # Draw every invoice line onto the image.

    x_position = 100

    y_position = 80


    for index, line in enumerate(EXPECTED_LINES):

        selected_font = (
            heading_font
            if index < 2
            else body_font
        )

        draw.text(

            (x_position, y_position),

            line,

            fill="black",

            font=selected_font

        )

        y_position += 105


    # Save the synthetic image as a PNG.

    image.save(
        output_path,
        dpi=(300, 300)
    )


    image.close()


# ==========================================
# 3. NORMALIZE RECOGNIZED TEXT
# ==========================================

def normalize_text(
    text: str
) -> str:

    # Ignore differences in capitalization
    # and unnecessary whitespace.

    return " ".join(
        text.casefold().split()
    )


# ==========================================
# 4. RUN THE OCR SMOKE TEST
# ==========================================

def run_ocr_test():

    print("=" * 60)

    print("DOCUFLOW AI - FIRST OCR SMOKE TEST")

    print("=" * 60)


    # --------------------------------------
    # STAGE 1: VERIFY OCR ENGINE
    # --------------------------------------

    print(
        "\nTesseract Version:",
        pytesseract.get_tesseract_version()
    )

    print(
        "Available Languages:",
        pytesseract.get_languages(config="")
    )


    # Create a temporary directory.
    # The generated image will automatically
    # be deleted after the test finishes.

    with TemporaryDirectory() as temp_directory:


        image_path = (
            Path(temp_directory)
            / "synthetic_invoice.png"
        )


        # ----------------------------------
        # STAGE 2: GENERATE INVOICE IMAGE
        # ----------------------------------

        generate_invoice_image(
            image_path
        )

        print("\nSynthetic Invoice Image: CREATED")

        print(
            "Image Size:",
            image_path.stat().st_size,
            "bytes"
        )


        # ----------------------------------
        # STAGE 3: PERFORM OCR
        # ----------------------------------

        print("\nPerforming OCR...")

        start_time = time.perf_counter()


        with Image.open(image_path) as image:

            print(
                "Image Dimensions:",
                image.size
            )

            extracted_text = pytesseract.image_to_string(

                image,

                lang="eng",

                config="--oem 1 --psm 6",

                timeout=30

            )


        elapsed_time = (
            time.perf_counter() - start_time
        )


        # ----------------------------------
        # STAGE 4: DISPLAY RECOGNIZED TEXT
        # ----------------------------------

        print("\n===== EXTRACTED OCR TEXT =====\n")

        print(extracted_text)


        # ----------------------------------
        # STAGE 5: VERIFY EXPECTED LINES
        # ----------------------------------

        print("\n===== OCR VERIFICATION =====")

        normalized_output = normalize_text(
            extracted_text
        )

        correct_lines = 0


        for expected_line in EXPECTED_LINES:

            normalized_expected = normalize_text(
                expected_line
            )


            if normalized_expected in normalized_output:

                correct_lines += 1

                print(
                    f"[PASS] {expected_line}"
                )

            else:

                print(
                    f"[FAIL] {expected_line}"
                )


        # ----------------------------------
        # STAGE 6: CALCULATE MATCH RATE
        # ----------------------------------

        total_lines = len(EXPECTED_LINES)

        match_rate = (
            correct_lines / total_lines * 100
        )


        # ----------------------------------
        # STAGE 7: DISPLAY FINAL SUMMARY
        # ----------------------------------

        print("\n" + "=" * 60)

        print("OCR SMOKE TEST SUMMARY")

        print("=" * 60)

        print(
            f"Expected Lines Found: "
            f"{correct_lines}/{total_lines}"
        )

        print(
            f"Line Match Rate: {match_rate:.2f}%"
        )

        print(
            f"OCR Processing Time: "
            f"{elapsed_time:.3f} seconds"
        )


        if correct_lines == total_lines:

            print("\nOCR SMOKE TEST: PASSED")

        else:

            print("\nOCR SMOKE TEST: FAILED")

            raise SystemExit(1)


        print("=" * 60)


# ==========================================
# 5. PROGRAM ENTRY POINT
# ==========================================

if __name__ == "__main__":

    run_ocr_test()
