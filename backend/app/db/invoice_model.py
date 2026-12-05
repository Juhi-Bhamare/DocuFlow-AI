# DOCUFLOW AI - INVOICE DATABASE MODEL

import unittest

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    Uuid,
    func
)

from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql

from .base import Base
from .document_model import Document


# ==========================================
# 1. INVOICE DATABASE MODEL
# ==========================================

class InvoiceRecord(Base):
    """Store structured financial information from an invoice."""

    __tablename__ = "invoices"

    __table_args__ = (

        # Optional text fields must not contain empty values.

        CheckConstraint(
            "invoice_number IS NULL OR "
            "char_length(btrim(invoice_number)) > 0",
            name="invoice_number_nonblank"
        ),

        CheckConstraint(
            "vendor_name IS NULL OR "
            "char_length(btrim(vendor_name)) > 0",
            name="vendor_name_nonblank"
        ),

        # Currency must contain three uppercase letters.

        CheckConstraint(
            "currency IS NULL OR "
            "currency ~ '^[A-Z]{3}$'",
            name="valid_currency"
        ),

        # Financial values must be nonnegative and finite.

        CheckConstraint(
            "subtotal IS NULL OR "
            "(subtotal >= 0 AND subtotal < 'Infinity'::numeric)",
            name="valid_subtotal"
        ),

        CheckConstraint(
            "tax IS NULL OR "
            "(tax >= 0 AND tax < 'Infinity'::numeric)",
            name="valid_tax"
        ),

        CheckConstraint(
            "total IS NULL OR "
            "(total >= 0 AND total < 'Infinity'::numeric)",
            name="valid_total"
        ),
    )

    # One invoice record per document.
    # Account ownership is inherited through the document.

    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            Document.__table__.c.id,
            ondelete="CASCADE"
        ),
        primary_key=True
    )

    # Invoice identification.

    invoice_number: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    vendor_name: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    invoice_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True
    )

    currency: Mapped[str | None] = mapped_column(
        String(3),
        nullable=True
    )

    # Use exact decimal numbers, not floating-point numbers.
    # No fixed scale is imposed to avoid silently rounding
    # the extracted financial values.

    subtotal: Mapped[Decimal | None] = mapped_column(
        Numeric(asdecimal=True),
        nullable=True
    )

    tax: Mapped[Decimal | None] = mapped_column(
        Numeric(asdecimal=True),
        nullable=True
    )

    total: Mapped[Decimal | None] = mapped_column(
        Numeric(asdecimal=True),
        nullable=True
    )

    # Record timestamps.

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )


# ==========================================
# 2. AUTOMATED MODEL TESTS
# ==========================================

class InvoiceModelTests(unittest.TestCase):

    def setUp(self):
        self.table = InvoiceRecord.__table__

    def test_table_name_and_schema(self):

        self.assertEqual(self.table.name, "invoices")
        self.assertEqual(self.table.schema, "docuflow")

    def test_primary_key_and_foreign_key(self):

        column = self.table.c.document_id

        self.assertTrue(column.primary_key)
        self.assertFalse(column.nullable)
        self.assertIsInstance(column.type, Uuid)

        self.assertEqual(
            self.table.primary_key.name,
            "pk_invoices"
        )

        foreign_key = next(iter(column.foreign_keys))

        self.assertEqual(
            foreign_key.target_fullname,
            "docuflow.documents.id"
        )

        self.assertEqual(foreign_key.ondelete, "CASCADE")

    def test_nullable_financial_fields(self):

        fields = (
            "invoice_number",
            "vendor_name",
            "invoice_date",
            "currency",
            "subtotal",
            "tax",
            "total"
        )

        for name in fields:
            with self.subTest(column=name):
                self.assertTrue(self.table.c[name].nullable)

    def test_text_date_and_currency_types(self):

        self.assertIsInstance(
            self.table.c.invoice_number.type,
            Text
        )

        self.assertIsInstance(
            self.table.c.vendor_name.type,
            Text
        )

        self.assertIsInstance(
            self.table.c.invoice_date.type,
            Date
        )

        self.assertIsInstance(
            self.table.c.currency.type,
            String
        )

        self.assertEqual(
            self.table.c.currency.type.length,
            3
        )

    def test_decimal_column_configuration(self):

        for name in ("subtotal", "tax", "total"):

            with self.subTest(column=name):

                column_type = self.table.c[name].type

                self.assertIsInstance(column_type, Numeric)
                self.assertTrue(column_type.asdecimal)
                self.assertIsNone(column_type.precision)
                self.assertIsNone(column_type.scale)

    def test_check_constraints(self):

        names = {
            constraint.name
            for constraint in self.table.constraints
            if isinstance(constraint, CheckConstraint)
        }

        self.assertEqual(
            names,
            {
                "ck_invoices_invoice_number_nonblank",
                "ck_invoices_vendor_name_nonblank",
                "ck_invoices_valid_currency",
                "ck_invoices_valid_subtotal",
                "ck_invoices_valid_tax",
                "ck_invoices_valid_total"
            }
        )

    def test_complete_invoice_object(self):

        document_id = uuid4()

        invoice = InvoiceRecord(
            document_id=document_id,
            invoice_number="INV-001",
            vendor_name="ABC Technologies",
            invoice_date=date(2026, 12, 5),
            currency="INR",
            subtotal=Decimal("10000.00"),
            tax=Decimal("1800.00"),
            total=Decimal("11800.00")
        )

        self.assertEqual(invoice.document_id, document_id)
        self.assertEqual(invoice.invoice_number, "INV-001")
        self.assertEqual(invoice.currency, "INR")
        self.assertIsInstance(invoice.total, Decimal)
        self.assertEqual(invoice.total, Decimal("11800.00"))

    def test_incomplete_invoice_object(self):

        invoice = InvoiceRecord(
            document_id=uuid4(),
            vendor_name="XYZ Solutions",
            total=Decimal("5000.00")
        )

        self.assertIsNone(invoice.invoice_number)
        self.assertIsNone(invoice.invoice_date)
        self.assertIsNone(invoice.currency)
        self.assertIsNone(invoice.subtotal)
        self.assertIsNone(invoice.tax)

        self.assertEqual(
            invoice.total,
            Decimal("5000.00")
        )

    def test_timestamp_configuration(self):

        for name in ("created_at", "updated_at"):

            with self.subTest(column=name):

                column = self.table.c[name]

                self.assertTrue(column.type.timezone)
                self.assertFalse(column.nullable)
                self.assertIsNotNone(column.server_default)

        self.assertIsNotNone(
            self.table.c.updated_at.onupdate
        )

    def test_shared_metadata_registration(self):

        self.assertIs(
            Base.metadata.tables["docuflow.invoices"],
            self.table
        )

        self.assertIn(
            "docuflow.documents",
            Base.metadata.tables
        )

    def test_postgresql_sql_generation(self):

        ddl = str(
            CreateTable(self.table).compile(
                dialect=postgresql.dialect()
            )
        )

        expected = (
            "CREATE TABLE docuflow.invoices",
            "document_id UUID NOT NULL",
            "invoice_date DATE",
            "currency VARCHAR(3)",
            "subtotal NUMERIC",
            "tax NUMERIC",
            "total NUMERIC",
            "REFERENCES docuflow.documents",
            "ON DELETE CASCADE",
            "CONSTRAINT pk_invoices",
            "CONSTRAINT ck_invoices_valid_total",
            "'Infinity'::numeric",
            "TIMESTAMP WITH TIME ZONE"
        )

        for value in expected:
            with self.subTest(sql=value):
                self.assertIn(value, ddl)


# ==========================================
# 3. RUN AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - INVOICE MODEL TEST")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():
        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("GENERATED POSTGRESQL TABLE DEFINITION")
    print("=" * 65)

    print(
        CreateTable(InvoiceRecord.__table__).compile(
            dialect=postgresql.dialect()
        )
    )

    print("Invoice Model Verification: PASSED")
    print("Database Tables Created: NO")
    print("=" * 65)
