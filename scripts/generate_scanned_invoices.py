# ==========================================
# DOCUFLOW AI - SCANNED INVOICE GENERATOR
# ==========================================

import time

from pathlib import Path

import pypdfium2 as pdfium

from pypdf import PdfReader

from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader


# ==========================================
# 1. PROJECT CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

SOURCE_DIRECTORY = (
    PROJECT_ROOT
    / "tests"
    / "fixtures"
    / "invoices"
)

OUTPUT_DIRECTORY = (
    PROJECT_ROOT
    / "tests"
    / "fixtures"
    / "scanned_invoices"
)

RENDER_DPI = 300

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024


# ==========================================
# 2. SYNTHETIC INVOICE CONFIGURATION
# ==========================================

INVOICE_FILES = [

    ("balanced_invoice.pdf", 1),

    ("mismatch_invoice.pdf", 1),

    ("incomplete_invoice.pdf", 1),

    ("multipage_invoice.pdf", 2)

]


# ==========================================
# 3. CONVERT DIGITAL PDF TO SCANNED PDF
# ==========================================

def generate_scanned_pdf(
    source_path: Path,
    output_path: Path
):

    start_time = time.perf_counter()


    # Verify that the original PDF exists.

    if not source_path.is_file():

        raise FileNotFoundError(
            f"Source PDF not found: {source_path.name}"
        )


    print(f"\nSource: {source_path.name}")

    print(f"Output: {output_path.name}")


    # Create a new PDF document.
    # Only images will be added to this document.

    scanned_pdf = canvas.Canvas(

        str(output_path),

        pageCompression=1

    )

    scanned_pdf.setTitle(
        f"Scanned Synthetic Invoice - {source_path.stem}"
    )

    scanned_pdf.setAuthor("DocuFlow AI")

    scanned_pdf.setSubject(
        "Synthetic image-based PDF for OCR testing"
    )


    # Open the original digital PDF.

    with pdfium.PdfDocument(
        str(source_path)
    ) as document:


        # Process each page individually.

        for page_index in range(len(document)):

            page = document[page_index]

            try:


                # Retrieve original page dimensions.

                page_width, page_height = page.get_size()


                # Render the PDF page into image pixels.

                bitmap = page.render(
                    scale=RENDER_DPI / 72
                )

                try:


                    # Convert the bitmap to a Pillow image.

                    with bitmap.to_pil() as image:


                        # Ensure a standard RGB image.

                        with image.convert("RGB") as rgb_image:


                            # Preserve original PDF page size.

                            scanned_pdf.setPageSize(
                                (
                                    page_width,
                                    page_height
                                )
                            )


                            # Embed the entire rendered image.
                            # No digital text is added.

                            scanned_pdf.drawImage(

                                ImageReader(rgb_image),

                                x=0,

                                y=0,

                                width=page_width,

                                height=page_height

                            )


                            print(
                                f"Page {page_index + 1}: "
                                f"{rgb_image.width} x "
                                f"{rgb_image.height} pixels"
                            )


                        # Finish the current PDF page.

                        scanned_pdf.showPage()


                finally:

                    # Release the native bitmap resource.

                    bitmap.close()


            finally:

                # Release the native PDF page resource.

                page.close()


    # Save the newly generated image-based PDF.

    scanned_pdf.save()


    elapsed_time = (
        time.perf_counter() - start_time
    )

    print(
        f"Generation Time: {elapsed_time:.3f} seconds"
    )


# ==========================================
# 4. VERIFY SCANNED PDF
# ==========================================

def verify_scanned_pdf(
    pdf_path: Path,
    expected_pages: int
):

    print("\n===== SCANNED PDF VERIFICATION =====")


    # Ensure the generated file exists.

    assert pdf_path.is_file(), (
        "Generated PDF does not exist."
    )


    # Verify the file size.

    file_size = pdf_path.stat().st_size

    assert file_size > 0, (
        "Generated PDF is empty."
    )

    assert file_size <= MAX_FILE_SIZE_BYTES, (
        "Generated PDF exceeds the 10 MiB limit."
    )


    total_digital_characters = 0

    image_page_count = 0


    # Open the generated document using pypdf.

    with pdf_path.open("rb") as pdf_file:

        reader = PdfReader(pdf_file)

        page_count = len(reader.pages)


        # Verify that page count is preserved.

        assert page_count == expected_pages, (
            "Generated PDF has incorrect page count."
        )


        # Verify every page.

        for page_number, page in enumerate(
            reader.pages,
            start=1
        ):


            # Attempt normal digital text extraction.

            extracted_text = (
                page.extract_text() or ""
            ).strip()


            character_count = len(extracted_text)

            total_digital_characters += character_count


            # Verify the presence of an embedded image.

            embedded_images = len(page.images)


            assert embedded_images >= 1, (
                f"Page {page_number} contains no image."
            )

            image_page_count += 1


            print(
                f"Page {page_number}: "
                f"Digital Characters = {character_count}, "
                f"Embedded Images = {embedded_images}"
            )


            # A simulated scanned page must not
            # contain selectable digital text.

            assert character_count == 0, (
                f"Page {page_number} contains digital text."
            )


    # Display verification results.

    print(f"Pages: {page_count}")

    print(f"File Size: {file_size:,} bytes")

    print(f"Image-Based Pages: {image_page_count}")

    print(
        f"Digital Characters: "
        f"{total_digital_characters}"
    )

    print("OCR Required: True")

    print("Scanned PDF Verification: PASSED")

    return page_count, file_size


# ==========================================
# 5. GENERATE COMPLETE SCANNED DATASET
# ==========================================

def generate_dataset():

    print("=" * 60)

    print("DOCUFLOW AI - SYNTHETIC SCANNED PDF GENERATOR")

    print("=" * 60)


    # Create a separate output directory.

    OUTPUT_DIRECTORY.mkdir(

        parents=True,

        exist_ok=True

    )


    print(f"\nSource Directory: {SOURCE_DIRECTORY}")

    print(f"Output Directory: {OUTPUT_DIRECTORY}")

    print(f"Rendering Resolution: {RENDER_DPI} DPI")


    passed_files = 0

    total_pages = 0

    total_file_size = 0

    start_time = time.perf_counter()


    # Generate and verify each scanned invoice.

    for filename, expected_pages in INVOICE_FILES:

        print("\n" + "-" * 60)


        source_path = (
            SOURCE_DIRECTORY / filename
        )

        output_path = (
            OUTPUT_DIRECTORY / f"scanned_{filename}"
        )


        generate_scanned_pdf(

            source_path,

            output_path

        )


        page_count, file_size = verify_scanned_pdf(

            output_path,

            expected_pages

        )


        passed_files += 1

        total_pages += page_count

        total_file_size += file_size


    elapsed_time = (
        time.perf_counter() - start_time
    )


    # Display the complete dataset summary.

    print("\n" + "=" * 60)

    print("SCANNED PDF DATASET SUMMARY")

    print("=" * 60)

    print(
        f"Documents Generated: "
        f"{passed_files}/{len(INVOICE_FILES)}"
    )

    print(f"Total Pages: {total_pages}")

    print(f"Total Digital Characters: 0")

    print(
        f"Total Dataset Size: "
        f"{total_file_size / (1024 * 1024):.3f} MiB"
    )

    print(
        f"Total Generation Time: "
        f"{elapsed_time:.3f} seconds"
    )

    print("\nALL 4 SYNTHETIC SCANNED PDFS GENERATED")

    print("ALL 4 SCANNED PDF VERIFICATION TESTS PASSED")

    print("=" * 60)


# ==========================================
# 6. PROGRAM ENTRY POINT
# ==========================================

if __name__ == "__main__":

    generate_dataset()
