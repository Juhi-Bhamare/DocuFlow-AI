# ==========================================
# DOCUFLOW AI - SYNTHETIC PDF GENERATOR
# ==========================================

from pathlib import Path
from decimal import Decimal

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors

from pypdf import PdfReader


# ==========================================
# 1. PROJECT CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

OUTPUT_DIRECTORY = (
    PROJECT_ROOT / "tests" / "fixtures" / "invoices"
)

PAGE_WIDTH, PAGE_HEIGHT = A4

MARGIN = 45

NAVY = colors.HexColor("#172554")

LIGHT_BLUE = colors.HexColor("#EEF2FF")

GRAY = colors.HexColor("#64748B")

LIGHT_GRAY = colors.HexColor("#E2E8F0")

DARK = colors.HexColor("#1E293B")


# ==========================================
# 2. MONEY FORMATTING
# ==========================================

def format_money(amount: Decimal) -> str:
    """Format a financial amount with two decimal places."""

    return f"{amount:,.2f}"


# ==========================================
# 3. DRAW THE INVOICE HEADER
# ==========================================

def draw_header(
    pdf: canvas.Canvas,
    vendor: str,
    invoice_number: str,
    invoice_date: str | None,
    page_number: int,
    total_pages: int
):

    # Draw company information.

    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", 22)

    pdf.drawString(
        MARGIN,
        PAGE_HEIGHT - 65,
        vendor
    )

    pdf.setFillColor(GRAY)
    pdf.setFont("Helvetica", 10)

    pdf.drawString(
        MARGIN,
        PAGE_HEIGHT - 84,
        "Software Development & Consulting"
    )

    pdf.drawString(
        MARGIN,
        PAGE_HEIGHT - 99,
        "Nashik, Maharashtra, India"
    )

    # Draw the invoice title.

    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", 24)

    pdf.drawRightString(
        PAGE_WIDTH - MARGIN,
        PAGE_HEIGHT - 65,
        "INVOICE"
    )

    # Draw a horizontal divider.

    pdf.setStrokeColor(LIGHT_GRAY)

    pdf.line(
        MARGIN,
        PAGE_HEIGHT - 120,
        PAGE_WIDTH - MARGIN,
        PAGE_HEIGHT - 120
    )

    # Draw invoice metadata.

    pdf.setFillColor(DARK)
    pdf.setFont("Helvetica", 11)

    pdf.drawString(
        MARGIN,
        PAGE_HEIGHT - 145,
        f"Invoice Number: {invoice_number}"
    )

    if invoice_date is not None:

        pdf.drawString(
            MARGIN,
            PAGE_HEIGHT - 165,
            f"Invoice Date: {invoice_date}"
        )

    pdf.drawString(
        MARGIN,
        PAGE_HEIGHT - 185,
        "Bill To: Example Enterprises"
    )

    pdf.drawString(
        MARGIN,
        PAGE_HEIGHT - 205,
        "Currency: INR"
    )

    pdf.drawRightString(
        PAGE_WIDTH - MARGIN,
        PAGE_HEIGHT - 205,
        f"Page {page_number} of {total_pages}"
    )


# ==========================================
# 4. DRAW THE LINE ITEMS TABLE
# ==========================================

def draw_items(
    pdf: canvas.Canvas,
    items: list[tuple[str, Decimal]],
    start_y: float
) -> float:

    table_width = PAGE_WIDTH - (MARGIN * 2)

    # Draw the table header background.

    pdf.setFillColor(NAVY)

    pdf.rect(
        MARGIN,
        start_y - 30,
        table_width,
        30,
        fill=1,
        stroke=0
    )

    # Draw the column headings.

    pdf.setFillColor(colors.white)
    pdf.setFont("Helvetica-Bold", 11)

    pdf.drawString(
        MARGIN + 12,
        start_y - 19,
        "Description"
    )

    pdf.drawRightString(
        PAGE_WIDTH - MARGIN - 12,
        start_y - 19,
        "Amount (INR)"
    )

    current_y = start_y - 55

    # Draw each line item.

    pdf.setFont("Helvetica", 11)
    pdf.setFillColor(DARK)

    for description, amount in items:

        pdf.drawString(
            MARGIN + 12,
            current_y,
            description
        )

        pdf.drawRightString(
            PAGE_WIDTH - MARGIN - 12,
            current_y,
            format_money(amount)
        )

        pdf.setStrokeColor(LIGHT_GRAY)

        pdf.line(
            MARGIN,
            current_y - 12,
            PAGE_WIDTH - MARGIN,
            current_y - 12
        )

        current_y -= 35

    return current_y


# ==========================================
# 5. DRAW FINANCIAL TOTALS
# ==========================================

def draw_totals(
    pdf: canvas.Canvas,
    subtotal: Decimal | None,
    tax: Decimal | None,
    total: Decimal | None,
    start_y: float
):

    current_y = start_y - 15

    label_x = PAGE_WIDTH - MARGIN - 220

    value_x = PAGE_WIDTH - MARGIN - 12

    pdf.setFillColor(DARK)
    pdf.setFont("Helvetica", 11)

    # Missing amounts are intentionally omitted.

    if subtotal is not None:

        pdf.drawString(
            label_x,
            current_y,
            "Subtotal:"
        )

        pdf.drawRightString(
            value_x,
            current_y,
            format_money(subtotal)
        )

        current_y -= 28

    if tax is not None:

        pdf.drawString(
            label_x,
            current_y,
            "GST (18%):"
        )

        pdf.drawRightString(
            value_x,
            current_y,
            format_money(tax)
        )

        current_y -= 35

    if total is not None:

        pdf.setFillColor(LIGHT_BLUE)

        pdf.rect(
            label_x - 12,
            current_y - 15,
            232,
            38,
            fill=1,
            stroke=0
        )

        pdf.setFillColor(NAVY)
        pdf.setFont("Helvetica-Bold", 13)

        pdf.drawString(
            label_x,
            current_y,
            "Total Amount:"
        )

        pdf.drawRightString(
            value_x,
            current_y,
            format_money(total)
        )


# ==========================================
# 6. DRAW THE DOCUMENT FOOTER
# ==========================================

def draw_footer(pdf: canvas.Canvas):

    pdf.setStrokeColor(LIGHT_GRAY)

    pdf.line(
        MARGIN,
        75,
        PAGE_WIDTH - MARGIN,
        75
    )

    pdf.setFillColor(GRAY)
    pdf.setFont("Helvetica", 9)

    pdf.drawCentredString(
        PAGE_WIDTH / 2,
        55,
        "DOCUFLOW AI - SYNTHETIC TEST DOCUMENT"
    )

    pdf.drawCentredString(
        PAGE_WIDTH / 2,
        40,
        "Not a real commercial invoice."
    )


# ==========================================
# 7. GENERATE A SINGLE-PAGE INVOICE
# ==========================================

def generate_invoice(
    filename: str,
    invoice_number: str,
    vendor: str,
    invoice_date: str | None,
    items: list[tuple[str, Decimal]],
    subtotal: Decimal | None,
    tax: Decimal | None,
    total: Decimal | None
) -> Path:

    file_path = OUTPUT_DIRECTORY / filename

    pdf = canvas.Canvas(
        str(file_path),
        pagesize=A4
    )

    pdf.setTitle(
        f"Synthetic Invoice {invoice_number}"
    )

    pdf.setAuthor("DocuFlow AI")

    draw_header(
        pdf,
        vendor,
        invoice_number,
        invoice_date,
        page_number=1,
        total_pages=1
    )

    next_y = draw_items(
        pdf,
        items,
        PAGE_HEIGHT - 240
    )

    draw_totals(
        pdf,
        subtotal,
        tax,
        total,
        next_y
    )

    draw_footer(pdf)

    pdf.showPage()
    pdf.save()

    return file_path


# ==========================================
# 8. GENERATE A MULTIPAGE INVOICE
# ==========================================

def generate_multipage_invoice() -> Path:

    file_path = (
        OUTPUT_DIRECTORY / "multipage_invoice.pdf"
    )

    pdf = canvas.Canvas(
        str(file_path),
        pagesize=A4
    )

    pdf.setTitle("Synthetic Multipage Invoice")
    pdf.setAuthor("DocuFlow AI")

    # --------------------------------------
    # PAGE 1: INVOICE DETAILS AND LINE ITEMS
    # --------------------------------------

    draw_header(
        pdf,
        vendor="Global Software Solutions",
        invoice_number="INV-PDF-004",
        invoice_date="05 December 2026",
        page_number=1,
        total_pages=2
    )

    draw_items(
        pdf,
        [
            (
                "Enterprise software development",
                Decimal("15000")
            ),
            (
                "Technical integration services",
                Decimal("5000")
            )
        ],
        PAGE_HEIGHT - 240
    )

    pdf.setFillColor(GRAY)
    pdf.setFont("Helvetica-Oblique", 10)

    pdf.drawString(
        MARGIN,
        PAGE_HEIGHT - 420,
        "Financial summary continues on page 2."
    )

    draw_footer(pdf)

    pdf.showPage()

    # --------------------------------------
    # PAGE 2: FINANCIAL SUMMARY
    # --------------------------------------

    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", 22)

    pdf.drawString(
        MARGIN,
        PAGE_HEIGHT - 65,
        "INVOICE - FINANCIAL SUMMARY"
    )

    pdf.setFillColor(DARK)
    pdf.setFont("Helvetica", 11)

    pdf.drawString(
        MARGIN,
        PAGE_HEIGHT - 100,
        "Invoice Number: INV-PDF-004"
    )

    pdf.drawRightString(
        PAGE_WIDTH - MARGIN,
        PAGE_HEIGHT - 125,
        "Page 2 of 2"
    )

    draw_totals(
        pdf,
        subtotal=Decimal("20000"),
        tax=Decimal("3600"),
        total=Decimal("23600"),
        start_y=PAGE_HEIGHT - 170
    )

    draw_footer(pdf)

    pdf.showPage()
    pdf.save()

    return file_path


# ==========================================
# 9. VERIFY GENERATED PDF FILES
# ==========================================

def verify_pdf(
    file_path: Path,
    expected_pages: int
):

    if not file_path.is_file():

        raise FileNotFoundError(
            f"PDF was not created: {file_path}"
        )

    reader = PdfReader(str(file_path))

    actual_pages = len(reader.pages)

    if actual_pages != expected_pages:

        raise ValueError(
            f"Expected {expected_pages} pages, "
            f"found {actual_pages}."
        )

    # Verify that each page contains digital text.

    for page_number, page in enumerate(
        reader.pages,
        start=1
    ):

        text = page.extract_text() or ""

        if not text.strip():

            raise ValueError(
                f"No readable text on page {page_number}."
            )

    print(f"\nFile: {file_path.name}")
    print(f"Pages: {actual_pages}")
    print(f"Size: {file_path.stat().st_size} bytes")
    print("PDF Verification: PASSED")


# ==========================================
# 10. GENERATE ALL TEST INVOICES
# ==========================================

def main():

    print("=" * 55)
    print("DOCUFLOW AI - SYNTHETIC PDF GENERATOR")
    print("=" * 55)

    OUTPUT_DIRECTORY.mkdir(
        parents=True,
        exist_ok=True
    )

    print(f"\nOutput directory: {OUTPUT_DIRECTORY}")

    standard_items = [
        (
            "Software development services",
            Decimal("8000")
        ),
        (
            "Technical consultation",
            Decimal("2000")
        )
    ]

    # --------------------------------------
    # INVOICE 1: BALANCED
    # --------------------------------------

    balanced_pdf = generate_invoice(
        filename="balanced_invoice.pdf",
        invoice_number="INV-PDF-001",
        vendor="ABC Technologies",
        invoice_date="05 December 2026",
        items=standard_items,
        subtotal=Decimal("10000"),
        tax=Decimal("1800"),
        total=Decimal("11800")
    )

    verify_pdf(
        balanced_pdf,
        expected_pages=1
    )

    # --------------------------------------
    # INVOICE 2: FINANCIAL MISMATCH
    # --------------------------------------

    mismatch_pdf = generate_invoice(
        filename="mismatch_invoice.pdf",
        invoice_number="INV-PDF-002",
        vendor="ABC Technologies",
        invoice_date="05 December 2026",
        items=standard_items,
        subtotal=Decimal("10000"),
        tax=Decimal("1800"),
        total=Decimal("12000")
    )

    verify_pdf(
        mismatch_pdf,
        expected_pages=1
    )

    # --------------------------------------
    # INVOICE 3: INCOMPLETE INFORMATION
    # --------------------------------------

    incomplete_pdf = generate_invoice(
        filename="incomplete_invoice.pdf",
        invoice_number="INV-PDF-003",
        vendor="XYZ Solutions",
        invoice_date=None,
        items=[],
        subtotal=None,
        tax=None,
        total=Decimal("5000")
    )

    verify_pdf(
        incomplete_pdf,
        expected_pages=1
    )

    # --------------------------------------
    # INVOICE 4: MULTIPAGE DOCUMENT
    # --------------------------------------

    multipage_pdf = generate_multipage_invoice()

    verify_pdf(
        multipage_pdf,
        expected_pages=2
    )

    # --------------------------------------
    # FINAL SUMMARY
    # --------------------------------------

    print("\n" + "=" * 55)

    print("ALL 4 SYNTHETIC PDF INVOICES GENERATED")

    print("ALL 4 PDF VERIFICATION TESTS PASSED")

    print("=" * 55)


# ==========================================
# 11. PROGRAM ENTRY POINT
# ==========================================

if __name__ == "__main__":

    main()
