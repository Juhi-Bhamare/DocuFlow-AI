# DOCUFLOW AI - FINANCIAL RECORD REPOSITORY

from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import select, text, func
from sqlalchemy.orm import Session

from ..document_model import Document
from ..invoice_model import InvoiceRecord
from ..receipt_model import ReceiptRecord
from ..user_model import User

from ...schemas.invoice import InvoiceData
from ...schemas.receipt import ReceiptData


class FinancialRepositoryError(ValueError):
    """Raised when a financial repository operation is invalid."""


# ==========================================
# 1. FINANCIAL RECORD REPOSITORY
# ==========================================

class FinancialRepository:

    def __init__(self, session: Session):
        self.session = session

    def get_owned_document(
        self,
        user_id: UUID,
        document_id: UUID
    ) -> Document | None:

        if not isinstance(user_id, UUID):
            raise FinancialRepositoryError(
                "User ID must be a UUID."
            )

        if not isinstance(document_id, UUID):
            raise FinancialRepositoryError(
                "Document ID must be a UUID."
            )

        statement = select(Document).where(
            Document.id == document_id,
            Document.user_id == user_id
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    # ======================================
    # 2. SAVE FINANCIAL RECORD
    # ======================================

    def save_financial_record(
        self,
        user_id: UUID,
        document_id: UUID,
        data: InvoiceData | ReceiptData
    ) -> InvoiceRecord | ReceiptRecord:

        document = self.get_owned_document(
            user_id, document_id
        )

        if document is None:
            raise FinancialRepositoryError(
                "Document not found in this account."
            )

        # Select the appropriate database model.

        if isinstance(data, InvoiceData):

            expected_type = "invoice"
            record_model = InvoiceRecord
            schema_model = InvoiceData

        elif isinstance(data, ReceiptData):

            expected_type = "receipt"
            record_model = ReceiptRecord
            schema_model = ReceiptData

        else:

            raise FinancialRepositoryError(
                "Unsupported financial data type."
            )

        # Prevent invoices from being stored as receipts
        # and receipts from being stored as invoices.

        if document.document_type != expected_type:
            raise FinancialRepositoryError(
                "Financial data does not match document type."
            )

        # Revalidate the financial data before persistence.

        try:

            validated_data = schema_model.model_validate(
                data.model_dump()
            )

        except ValidationError:

            raise FinancialRepositoryError(
                "Financial data validation failed."
            ) from None

        # Prevent overwriting or storing both financial
        # record types for the same document.

        if (
            self.session.get(
                InvoiceRecord, document_id
            ) is not None

            or self.session.get(
                ReceiptRecord, document_id
            ) is not None
        ):

            raise FinancialRepositoryError(
                "A financial record already exists."
            )

        # Python-mode serialization preserves Decimal
        # and date objects.

        record = record_model(
            document_id=document_id,
            **validated_data.model_dump(mode="python")
        )

        self.session.add(record)

        # Execute the INSERT without committing.

        self.session.flush()

        return record

    # ======================================
    # 3. RETRIEVE FINANCIAL RECORD
    # ======================================

    def get_financial_record(
        self,
        user_id: UUID,
        document_id: UUID
    ) -> InvoiceData | ReceiptData | None:

        document = self.get_owned_document(
            user_id, document_id
        )

        if document is None:
            return None

        if document.document_type == "invoice":

            record_model = InvoiceRecord
            schema_model = InvoiceData

        elif document.document_type == "receipt":

            record_model = ReceiptRecord
            schema_model = ReceiptData

        else:
            return None

        record = self.session.get(
            record_model, document_id
        )

        if record is None:
            return None

        # Convert the database record back into our
        # existing Pydantic financial schema.

        values = {
            field: getattr(record, field)
            for field in schema_model.model_fields
        }

        return schema_model.model_validate(values)


# ==========================================
# 4. LIVE REPOSITORY VERIFICATION
# ==========================================

def run_live_tests():

    import time

    from datetime import date
    from decimal import Decimal

    from .document_repository import DocumentRepository

    from ...services.database_connection import (
        DatabaseConnection
    )

    print("=" * 65)
    print("DOCUFLOW AI - FINANCIAL REPOSITORY TEST")
    print("=" * 65)

    started = time.perf_counter()

    database = DatabaseConnection()

    user_a = uuid4()
    user_b = uuid4()

    document_ids = []
    checks = []

    def check(name, condition):

        if not condition:
            print(f"{name}: FAILED")
            raise AssertionError(name)

        checks.append(name)
        print(f"{name}: PASSED")

    def expect_rejection(name, operation):

        try:
            operation()

        except FinancialRepositoryError:
            check(name, True)
            return

        check(name, False)

    try:

        with database.session_factory() as session:

            try:

                identity = session.execute(text("""
                    SELECT
                        current_database(),
                        current_user,
                        current_schema()
                """)).one()

                if tuple(identity) != (
                    "docuflow_ai",
                    "docuflow_app",
                    "docuflow"
                ):
                    raise RuntimeError(
                        "Unexpected database identity."
                    )

                print("Database Identity: VERIFIED")

                session.add_all([
                    User(
                        id=user_a,
                        email=f"finance-{user_a.hex}@example.com"
                    ),
                    User(
                        id=user_b,
                        email=f"finance-{user_b.hex}@example.com"
                    )
                ])

                session.flush()

                documents = DocumentRepository(session)
                repository = FinancialRepository(session)

                def create_document(owner, filename, doc_type):

                    document = documents.create_document(
                        user_id=owner,
                        original_filename=filename,
                        file_size_bytes=2048
                    )

                    document.document_type = doc_type

                    session.flush()

                    document_ids.append(document.id)

                    return document.id

                invoice_id = create_document(
                    user_a, "invoice.pdf", "invoice"
                )

                receipt_id = create_document(
                    user_a, "receipt.pdf", "receipt"
                )

                empty_id = create_document(
                    user_a, "empty.pdf", "invoice"
                )

                other_id = create_document(
                    user_a, "other.pdf", "other"
                )

                # Prepare synthetic financial data.

                invoice = InvoiceData(
                    invoice_number="FIN-INV-001",
                    vendor_name="Synthetic Technologies",
                    invoice_date=date(2026, 12, 5),
                    currency="INR",
                    subtotal=Decimal("10000.123456"),
                    tax=Decimal("1800.000000"),
                    total=Decimal("11800.123456")
                )

                receipt = ReceiptData(
                    receipt_number="FIN-REC-001",
                    merchant_name="Synthetic Store",
                    receipt_date=date(2026, 12, 5),
                    currency="INR",
                    subtotal=None,
                    tax=None,
                    total_paid=Decimal("2520.50"),
                    payment_method="UPI"
                )

                print("\n--- FINANCIAL RECORD STORAGE ---")

                repository.save_financial_record(
                    user_a, invoice_id, invoice
                )

                repository.save_financial_record(
                    user_a, receipt_id, receipt
                )

                # Force SQLAlchemy to reload stored values.

                session.expire_all()

                stored_invoice = repository.get_financial_record(
                    user_a, invoice_id
                )

                stored_receipt = repository.get_financial_record(
                    user_a, receipt_id
                )

                check(
                    "Invoice financial data round trip",
                    stored_invoice == invoice
                )

                check(
                    "Receipt financial data round trip",
                    stored_receipt == receipt
                )

                check(
                    "Exact decimal precision preserved",
                    isinstance(stored_invoice.total, Decimal)
                    and stored_invoice.total
                    == Decimal("11800.123456")
                )

                check(
                    "Missing financial fields preserved",
                    stored_receipt.subtotal is None
                    and stored_receipt.tax is None
                )

                print("\n--- ACCOUNT ISOLATION ---")

                check(
                    "Missing financial record returns None",
                    repository.get_financial_record(
                        user_a, empty_id
                    ) is None
                )

                check(
                    "Cross-account financial retrieval blocked",
                    repository.get_financial_record(
                        user_b, invoice_id
                    ) is None

                    and repository.get_financial_record(
                        user_b, receipt_id
                    ) is None
                )

                expect_rejection(
                    "Cross-account financial writing blocked",
                    lambda: repository.save_financial_record(
                        user_b, empty_id, invoice
                    )
                )

                print("\n--- FINANCIAL VALIDATION ---")

                expect_rejection(
                    "Mismatched document type rejected",
                    lambda: repository.save_financial_record(
                        user_a, empty_id, receipt
                    )
                )

                expect_rejection(
                    "Unsupported document type rejected",
                    lambda: repository.save_financial_record(
                        user_a, other_id, invoice
                    )
                )

                expect_rejection(
                    "Existing financial record cannot be overwritten",
                    lambda: repository.save_financial_record(
                        user_a, invoice_id, invoice
                    )
                )

                expect_rejection(
                    "Invalid UUID rejected",
                    lambda: repository.get_financial_record(
                        "invalid-user-id", invoice_id
                    )
                )

                # Pydantic model_copy can bypass validation.
                # Verify that the repository catches this.

                invalid_invoice = invoice.model_copy(
                    update={"total": Decimal("-100")}
                )

                expect_rejection(
                    "Invalid financial amount rejected",
                    lambda: repository.save_financial_record(
                        user_a, empty_id, invalid_invoice
                    )
                )

            finally:

                session.rollback()

                print("\nTest Transaction: ROLLED BACK")

        print("\n--- CLEANUP VERIFICATION ---")

        with database.session_factory() as session:

            remaining_users = session.scalar(
                select(func.count())
                .select_from(User)
                .where(User.id.in_([user_a, user_b]))
            )

            remaining_documents = session.scalar(
                select(func.count())
                .select_from(Document)
                .where(Document.id.in_(document_ids))
            )

            remaining_invoices = session.scalar(
                select(func.count())
                .select_from(InvoiceRecord)
                .where(
                    InvoiceRecord.document_id.in_(document_ids)
                )
            )

            remaining_receipts = session.scalar(
                select(func.count())
                .select_from(ReceiptRecord)
                .where(
                    ReceiptRecord.document_id.in_(document_ids)
                )
            )

            print("Remaining synthetic users:", remaining_users)
            print("Remaining documents:", remaining_documents)
            print("Remaining invoices:", remaining_invoices)
            print("Remaining receipts:", remaining_receipts)

            check(
                "Complete test transaction rollback",
                remaining_users == 0
                and remaining_documents == 0
                and remaining_invoices == 0
                and remaining_receipts == 0
            )

    finally:

        database.dispose()

        print("Database Engine Disposed: YES")

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL FINANCIAL REPOSITORY TEST SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {len(checks)}/13")
    print(f"Checks Failed: {13 - len(checks)}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if len(checks) != 13:
        raise SystemExit(1)

    print("Financial Repository Verification: PASSED")
    print("ALL 13 FINANCIAL REPOSITORY CHECKS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    run_live_tests()