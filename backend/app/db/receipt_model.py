# DOCUFLOW AI - RECEIPT DATABASE MODEL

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
# 1. RECEIPT DATABASE MODEL
# ==========================================

class ReceiptRecord(Base):
    """Store structured financial information from a receipt."""

    __tablename__ = "receipts"

    __table_args__ = (

        # Optional text fields cannot be blank.

        CheckConstraint(
            "receipt_number IS NULL OR "
            "char_length(btrim(receipt_number)) > 0",
            name="receipt_number_nonblank"
        ),

        CheckConstraint(
            "merchant_name IS NULL OR "
            "char_length(btrim(merchant_name)) > 0",
            name="merchant_name_nonblank"
        ),

        CheckConstraint(
            "payment_method IS NULL OR "
            "char_length(btrim(payment_method)) > 0",
            name="payment_method_nonblank"
        ),

        # Validate currency code format.

        CheckConstraint(
            "currency IS NULL OR "
            "currency ~ '^[A-Z]{3}$'",
            name="valid_currency"
        ),

        # Financial amounts must be nonnegative and finite.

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
            "total_paid IS NULL OR "
            "(total_paid >= 0 AND total_paid < 'Infinity'::numeric)",
            name="valid_total_paid"
        ),
    )

    # One receipt record per document.

    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            Document.__table__.c.id,
            ondelete="CASCADE"
        ),
        primary_key=True
    )

    # Receipt identification.

    receipt_number: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    merchant_name: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    receipt_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True
    )

    currency: Mapped[str | None] = mapped_column(
        String(3),
        nullable=True
    )

    # Exact financial amounts.
    # Missing values remain NULL.

    subtotal: Mapped[Decimal | None] = mapped_column(
        Numeric(asdecimal=True),
        nullable=True
    )

    tax: Mapped[Decimal | None] = mapped_column(
        Numeric(asdecimal=True),
        nullable=True
    )

    total_paid: Mapped[Decimal | None] = mapped_column(
        Numeric(asdecimal=True),
        nullable=True
    )

    # Payment method extracted from the receipt.

    payment_method: Mapped[str | None] = mapped_column(
        Text,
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

class ReceiptModelTests(unittest.TestCase):

    def setUp(self):
        self.table = ReceiptRecord.__table__

    def test_table_name_and_schema(self):

        self.assertEqual(self.table.name, "receipts")
        self.assertEqual(self.table.schema, "docuflow")

    def test_primary_key_and_foreign_key(self):

        column = self.table.c.document_id

        self.assertTrue(column.primary_key)
        self.assertFalse(column.nullable)
        self.assertIsInstance(column.type, Uuid)

        self.assertEqual(
            self.table.primary_key.name,
            "pk_receipts"
        )

        foreign_key = next(iter(column.foreign_keys))

        self.assertEqual(
            foreign_key.target_fullname,
            "docuflow.documents.id"
        )

        self.assertEqual(foreign_key.ondelete, "CASCADE")

    def test_nullable_receipt_fields(self):

        fields = (
            "receipt_number",
            "merchant_name",
            "receipt_date",
            "currency",
            "subtotal",
            "tax",
            "total_paid",
            "payment_method"
        )

        for name in fields:
            with self.subTest(column=name):
                self.assertTrue(self.table.c[name].nullable)

    def test_column_types(self):

        for name in (
            "receipt_number",
            "merchant_name",
            "payment_method"
        ):
            self.assertIsInstance(
                self.table.c[name].type,
                Text
            )

        self.assertIsInstance(
            self.table.c.receipt_date.type,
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

        for name in ("subtotal", "tax", "total_paid"):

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
                "ck_receipts_receipt_number_nonblank",
                "ck_receipts_merchant_name_nonblank",
                "ck_receipts_payment_method_nonblank",
                "ck_receipts_valid_currency",
                "ck_receipts_valid_subtotal",
                "ck_receipts_valid_tax",
                "ck_receipts_valid_total_paid"
            }
        )

    def test_complete_receipt_object(self):

        document_id = uuid4()

        receipt = ReceiptRecord(
            document_id=document_id,
            receipt_number="COS-927",
            merchant_name="Cedar Office Supplies",
            receipt_date=date(2026, 12, 2),
            currency="INR",
            subtotal=Decimal("2400.00"),
            tax=Decimal("120.00"),
            total_paid=Decimal("2520.00"),
            payment_method="Card"
        )

        self.assertEqual(receipt.document_id, document_id)
        self.assertEqual(receipt.receipt_number, "COS-927")
        self.assertEqual(receipt.currency, "INR")
        self.assertEqual(receipt.payment_method, "Card")
        self.assertIsInstance(receipt.total_paid, Decimal)

        self.assertEqual(
            receipt.total_paid,
            Decimal("2520.00")
        )

    def test_incomplete_receipt_object(self):

        receipt = ReceiptRecord(
            document_id=uuid4(),
            merchant_name="Example Store",
            total_paid=Decimal("500.00")
        )

        self.assertIsNone(receipt.receipt_number)
        self.assertIsNone(receipt.receipt_date)
        self.assertIsNone(receipt.currency)
        self.assertIsNone(receipt.subtotal)
        self.assertIsNone(receipt.tax)
        self.assertIsNone(receipt.payment_method)

        self.assertEqual(
            receipt.total_paid,
            Decimal("500.00")
        )

    def test_multilingual_merchant_name(self):

        merchant_name = "श्री गणेश किराणा दुकान"

        receipt = ReceiptRecord(
            document_id=uuid4(),
            merchant_name=merchant_name,
            currency="INR",
            total_paid=Decimal("250.50"),
            payment_method="UPI"
        )

        self.assertEqual(
            receipt.merchant_name,
            merchant_name
        )

        self.assertEqual(receipt.payment_method, "UPI")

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
            Base.metadata.tables["docuflow.receipts"],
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
            "CREATE TABLE docuflow.receipts",
            "document_id UUID NOT NULL",
            "receipt_number TEXT",
            "merchant_name TEXT",
            "receipt_date DATE",
            "currency VARCHAR(3)",
            "subtotal NUMERIC",
            "tax NUMERIC",
            "total_paid NUMERIC",
            "payment_method TEXT",
            "REFERENCES docuflow.documents",
            "ON DELETE CASCADE",
            "CONSTRAINT pk_receipts",
            "CONSTRAINT ck_receipts_valid_total_paid",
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
    print("DOCUFLOW AI - RECEIPT MODEL TEST")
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
        CreateTable(ReceiptRecord.__table__).compile(
            dialect=postgresql.dialect()
        )
    )

    print("Receipt Model Verification: PASSED")
    print("Database Tables Created: NO")
    print("=" * 65)
