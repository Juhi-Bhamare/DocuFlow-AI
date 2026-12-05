# DOCUFLOW AI - LIVE DATABASE CONSTRAINT TESTS

import time

from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select, text, func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from backend.app.db.model_registry import (
    User,
    Document,
    DocumentFingerprintRecord,
    InvoiceRecord,
    ReceiptRecord,
    ProcessingHistoryRecord,
    DocumentReviewRecord,
    DuplicateMatchRecord
)

from backend.app.services.database_connection import (
    DatabaseConnection
)


# ==========================================
# 1. DATABASE TABLE REFERENCES
# ==========================================

USERS = User.__table__
DOCUMENTS = Document.__table__
FINGERPRINTS = DocumentFingerprintRecord.__table__
INVOICES = InvoiceRecord.__table__
RECEIPTS = ReceiptRecord.__table__
HISTORY = ProcessingHistoryRecord.__table__
REVIEWS = DocumentReviewRecord.__table__
MATCHES = DuplicateMatchRecord.__table__


# ==========================================
# 2. LIVE DATABASE TEST SERVICE
# ==========================================

class DatabaseConstraintTests:

    def __init__(self):

        self.checks = {}

        # Unique synthetic identifiers for every test run.

        self.user_id = uuid4()
        self.invoice_id = uuid4()
        self.receipt_id = uuid4()
        self.candidate_id = uuid4()
        self.history_id = uuid4()

        self.email = (
            f"constraint-test-{self.user_id.hex}@example.com"
        )

        self.file_hash = "a" * 64

    def check(self, name, condition):

        passed = bool(condition)

        self.checks[name] = passed

        print(
            f"{name}: "
            f"{'PASSED' if passed else 'FAILED'}"
        )

        if not passed:
            raise AssertionError(name)

    # ======================================
    # 3. DATABASE IDENTITY VERIFICATION
    # ======================================

    def verify_database(self, connection):

        identity = connection.execute(text("""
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

        revision = connection.execute(text("""
            SELECT version_num
            FROM docuflow.alembic_version
        """)).scalar_one()

        if revision != "3a63078b09d2":
            raise RuntimeError(
                "Unexpected migration revision."
            )

        print("Database Identity: VERIFIED")
        print("Migration Revision:", revision)

    # ======================================
    # 4. CREATE SYNTHETIC TEST RECORDS
    # ======================================

    def insert_test_records(self, connection):

        # Create a synthetic account.

        connection.execute(
            USERS.insert().values(
                id=self.user_id,
                email=self.email
            )
        )

        # Create an invoice document.

        connection.execute(
            DOCUMENTS.insert().values(
                id=self.invoice_id,
                user_id=self.user_id,
                original_filename="test_invoice.pdf",
                storage_key=f"tests/{self.invoice_id}.pdf",
                file_size_bytes=2048,
                page_count=1,
                document_type="invoice",
                status="processed",
                extraction_method="digital_text",
                extracted_text="Synthetic invoice",
                requires_review=False
            )
        )

        # Create a receipt document.

        connection.execute(
            DOCUMENTS.insert().values(
                id=self.receipt_id,
                user_id=self.user_id,
                original_filename="test_receipt.pdf",
                storage_key=f"tests/{self.receipt_id}.pdf",
                file_size_bytes=1024,
                document_type="receipt",
                status="processed",
                requires_review=False
            )
        )

        # Create a duplicate candidate.
        # Allow PostgreSQL to apply its default values.

        connection.execute(
            DOCUMENTS.insert().values(
                id=self.candidate_id,
                user_id=self.user_id,
                original_filename="test_invoice_copy.pdf",
                storage_key=f"tests/{self.candidate_id}.pdf",
                file_size_bytes=2048
            )
        )

        # Store fingerprints.

        connection.execute(
            FINGERPRINTS.insert().values(
                document_id=self.invoice_id,
                file_hash=self.file_hash,
                text_hash="b" * 64,
                financial_fingerprint="c" * 64
            )
        )

        connection.execute(
            FINGERPRINTS.insert().values(
                document_id=self.candidate_id,
                file_hash=self.file_hash
            )
        )

        # Store exact financial values.

        connection.execute(
            INVOICES.insert().values(
                document_id=self.invoice_id,
                invoice_number="TEST-INV-001",
                vendor_name="Synthetic Vendor",
                invoice_date=date(2026, 12, 5),
                currency="INR",
                subtotal=Decimal("10000.123456"),
                tax=Decimal("1800.000000"),
                total=Decimal("11800.123456")
            )
        )

        # Store a receipt with missing tax information.

        connection.execute(
            RECEIPTS.insert().values(
                document_id=self.receipt_id,
                receipt_number="TEST-REC-001",
                merchant_name="Synthetic Merchant",
                receipt_date=date(2026, 12, 5),
                currency="INR",
                total_paid=Decimal("2520.50"),
                payment_method="UPI"
            )
        )

        # Store processing metadata.

        connection.execute(
            HISTORY.insert().values(
                id=self.history_id,
                document_id=self.invoice_id,
                outcome="completed",
                route="invoice",
                duration_ms=4800,
                details={
                    "model": "qwen3:4b",
                    "requires_review": False
                }
            )
        )

        # Store a pending review.

        connection.execute(
            REVIEWS.insert().values(
                document_id=self.candidate_id,
                review_reasons=["Exact file duplicate detected."]
            )
        )

        # Store the duplicate relationship.

        connection.execute(
            MATCHES.insert().values(
                candidate_document_id=self.candidate_id,
                matched_document_id=self.invoice_id,
                strongest_match="exact_file",
                matches_file=True,
                matches_text=False,
                matches_financial=False
            )
        )

        self.check(
            "Valid records accepted by all eight tables",
            True
        )

    # ======================================
    # 5. VERIFY VALID DATABASE VALUES
    # ======================================

    def verify_valid_records(self, connection):

        document = connection.execute(
            select(DOCUMENTS).where(
                DOCUMENTS.c.id == self.candidate_id
            )
        ).mappings().one()

        self.check(
            "Document server defaults",
            document["mime_type"] == "application/pdf"
            and document["document_type"] == "unknown"
            and document["status"] == "uploaded"
            and document["requires_review"] is True
        )

        review = connection.execute(
            select(REVIEWS).where(
                REVIEWS.c.document_id == self.candidate_id
            )
        ).mappings().one()

        self.check(
            "Conservative review defaults",
            review["status"] == "pending"
            and review["block_automatic_registration"] is True
            and review["reviewer_id"] is None
            and review["reviewed_at"] is None
        )

        invoice = connection.execute(
            select(INVOICES).where(
                INVOICES.c.document_id == self.invoice_id
            )
        ).mappings().one()

        self.check(
            "Exact invoice decimal precision",
            isinstance(invoice["total"], Decimal)
            and invoice["total"] == Decimal("11800.123456")
        )

        receipt = connection.execute(
            select(RECEIPTS).where(
                RECEIPTS.c.document_id == self.receipt_id
            )
        ).mappings().one()

        self.check(
            "Receipt nullable financial fields",
            receipt["tax"] is None
            and receipt["subtotal"] is None
            and receipt["total_paid"] == Decimal("2520.50")
        )

        history = connection.execute(
            select(HISTORY).where(
                HISTORY.c.id == self.history_id
            )
        ).mappings().one()

        self.check(
            "Processing metadata JSONB round trip",
            history["details"] == {
                "model": "qwen3:4b",
                "requires_review": False
            }
        )

        duplicate = connection.execute(
            select(MATCHES).where(
                MATCHES.c.candidate_document_id
                == self.candidate_id
            )
        ).mappings().one()

        self.check(
            "Duplicate match record integrity",
            duplicate["strongest_match"] == "exact_file"
            and duplicate["matches_file"] is True
            and duplicate["matches_text"] is False
            and duplicate["matches_financial"] is False
        )

    # ======================================
    # 6. EXPECTED CONSTRAINT VIOLATION
    # ======================================

    def expect_rejection(
        self,
        connection,
        name,
        statement,
        expected_sqlstate,
        expected_constraint
    ):

        try:

            # SAVEPOINT protects the outer transaction.
            # An invalid statement rolls back only this test.

            with connection.begin_nested():

                connection.execute(statement)

                # Reaching here means PostgreSQL accepted
                # an operation that should have failed.

                raise AssertionError(
                    f"Invalid operation accepted: {name}"
                )

        except IntegrityError as exc:

            sqlstate = getattr(
                exc.orig,
                "sqlstate",
                None
            )

            diagnostics = getattr(
                exc.orig,
                "diag",
                None
            )

            constraint = getattr(
                diagnostics,
                "constraint_name",
                None
            )

            self.check(
                name,
                sqlstate == expected_sqlstate
                and constraint == expected_constraint
            )

            print(f"   SQLSTATE: {sqlstate}")
            print(f"   Constraint: {constraint}")

    # ======================================
    # 7. INVALID DATABASE OPERATIONS
    # ======================================

    def verify_invalid_records(self, connection):

        # TEST 8: Duplicate account email.

        self.expect_rejection(
            connection,
            "Duplicate account email rejected",
            USERS.insert().values(
                id=uuid4(),
                email=self.email
            ),
            "23505",
            "uq_users_email"
        )

        # TEST 9: Nonexistent document owner.

        invalid_id = uuid4()

        self.expect_rejection(
            connection,
            "Nonexistent document owner rejected",
            DOCUMENTS.insert().values(
                id=invalid_id,
                user_id=uuid4(),
                original_filename="invalid.pdf",
                storage_key=f"tests/{invalid_id}.pdf",
                file_size_bytes=100
            ),
            "23503",
            "fk_documents_user_id_users"
        )

        # TEST 10: Invalid file size.

        self.expect_rejection(
            connection,
            "Oversized document rejected",
            DOCUMENTS.update().where(
                DOCUMENTS.c.id == self.invoice_id
            ).values(
                file_size_bytes=10485761
            ),
            "23514",
            "ck_documents_valid_file_size"
        )

        # TEST 11: Invalid page count.

        self.expect_rejection(
            connection,
            "Invalid page count rejected",
            DOCUMENTS.update().where(
                DOCUMENTS.c.id == self.invoice_id
            ).values(
                page_count=21
            ),
            "23514",
            "ck_documents_valid_page_count"
        )

        # TEST 12: Invalid SHA-256 hash.

        self.expect_rejection(
            connection,
            "Invalid SHA-256 hash rejected",
            FINGERPRINTS.update().where(
                FINGERPRINTS.c.document_id == self.invoice_id
            ).values(
                file_hash="invalid_hash"
            ),
            "23514",
            "ck_document_fingerprints_valid_file_hash"
        )

        # TEST 13: Negative financial amount.

        self.expect_rejection(
            connection,
            "Negative invoice amount rejected",
            INVOICES.update().where(
                INVOICES.c.document_id == self.invoice_id
            ).values(
                total=Decimal("-100")
            ),
            "23514",
            "ck_invoices_valid_total"
        )

        # TEST 14: NaN financial amount.

        self.expect_rejection(
            connection,
            "NaN invoice amount rejected",
            INVOICES.update().where(
                INVOICES.c.document_id == self.invoice_id
            ).values(
                total=Decimal("NaN")
            ),
            "23514",
            "ck_invoices_valid_total"
        )

        # TEST 15: Infinite financial amount.

        self.expect_rejection(
            connection,
            "Infinite receipt amount rejected",
            RECEIPTS.update().where(
                RECEIPTS.c.document_id == self.receipt_id
            ).values(
                total_paid=Decimal("Infinity")
            ),
            "23514",
            "ck_receipts_valid_total_paid"
        )

        # TEST 16: Pending review cannot be unblocked.

        self.expect_rejection(
            connection,
            "Unblocked pending review rejected",
            REVIEWS.update().where(
                REVIEWS.c.document_id == self.candidate_id
            ).values(
                block_automatic_registration=False
            ),
            "23514",
            "ck_document_reviews_registration_block_consistency"
        )

        # TEST 17: Rejection requires reviewer notes.

        self.expect_rejection(
            connection,
            "Rejection without explanation rejected",
            REVIEWS.update().where(
                REVIEWS.c.document_id == self.candidate_id
            ).values(
                status="rejected",
                reviewer_id=self.user_id,
                reviewed_at=func.now(),
                reviewer_notes=None
            ),
            "23514",
            "ck_document_reviews_rejection_notes_required"
        )

        # TEST 18: Failed processing requires an error code.

        self.expect_rejection(
            connection,
            "Failed processing without error code rejected",
            HISTORY.update().where(
                HISTORY.c.id == self.history_id
            ).values(
                outcome="failed",
                error_code=None
            ),
            "23514",
            "ck_processing_history_error_code_consistency"
        )

        # TEST 19: Processing metadata must be an object.

        self.expect_rejection(
            connection,
            "Invalid processing metadata rejected",
            HISTORY.update().where(
                HISTORY.c.id == self.history_id
            ).values(
                details=["invalid", "metadata"]
            ),
            "23514",
            "ck_processing_history_details_object"
        )

        # TEST 20: A document cannot match itself.

        self.expect_rejection(
            connection,
            "Self duplicate match rejected",
            MATCHES.insert().values(
                candidate_document_id=self.candidate_id,
                matched_document_id=self.candidate_id,
                strongest_match="exact_file",
                matches_file=True,
                matches_text=False,
                matches_financial=False
            ),
            "23514",
            "ck_duplicate_matches_different_documents"
        )

        # TEST 21: Strongest match must follow priority.

        self.expect_rejection(
            connection,
            "Inconsistent duplicate priority rejected",
            MATCHES.update().where(
                MATCHES.c.candidate_document_id
                == self.candidate_id
            ).values(
                strongest_match="financial_identity",
                matches_financial=True
            ),
            "23514",
            "ck_duplicate_matches_match_priority_consistency"
        )

        # TEST 22: Repeated directed duplicate pair.

        self.expect_rejection(
            connection,
            "Repeated duplicate pair rejected",
            MATCHES.insert().values(
                candidate_document_id=self.candidate_id,
                matched_document_id=self.invoice_id,
                strongest_match="exact_file",
                matches_file=True,
                matches_text=False,
                matches_financial=False
            ),
            "23505",
            "pk_duplicate_matches"
        )

        # TEST 23: User with documents cannot be deleted.

        self.expect_rejection(
            connection,
            "Deletion of document owner restricted",
            USERS.delete().where(
                USERS.c.id == self.user_id
            ),
            "23001",
            "fk_documents_user_id_users"
        )

    # ======================================
    # 8. VERIFY COMPLETE TEST CLEANUP
    # ======================================

    def verify_cleanup(self, connection):

        document_ids = [
            self.invoice_id,
            self.receipt_id,
            self.candidate_id
        ]

        targets = [
            (USERS, USERS.c.id, [self.user_id]),
            (DOCUMENTS, DOCUMENTS.c.id, document_ids),
            (
                FINGERPRINTS,
                FINGERPRINTS.c.document_id,
                document_ids
            ),
            (
                INVOICES,
                INVOICES.c.document_id,
                document_ids
            ),
            (
                RECEIPTS,
                RECEIPTS.c.document_id,
                document_ids
            ),
            (
                HISTORY,
                HISTORY.c.document_id,
                document_ids
            ),
            (
                REVIEWS,
                REVIEWS.c.document_id,
                document_ids
            ),
            (
                MATCHES,
                MATCHES.c.candidate_document_id,
                document_ids
            )
        ]

        remaining_rows = 0

        for table, column, identifiers in targets:

            count = connection.execute(
                select(func.count())
                .select_from(table)
                .where(column.in_(identifiers))
            ).scalar_one()

            remaining_rows += count

        print("Remaining synthetic records:", remaining_rows)

        self.check(
            "Complete test transaction rollback",
            remaining_rows == 0
        )


# ==========================================
# 9. RUN LIVE DATABASE TESTS
# ==========================================

def main():

    print("=" * 65)
    print("DOCUFLOW AI - LIVE DATABASE CONSTRAINT TESTS")
    print("=" * 65)

    started = time.perf_counter()

    database = None

    tests = DatabaseConstraintTests()

    try:

        database = DatabaseConnection()

        with database.engine.connect() as connection:

            # Outer transaction contains all test records.
            transaction = connection.begin()

            try:

                tests.verify_database(connection)

                print("\n--- VALID RECORD TESTS ---")

                tests.insert_test_records(connection)

                tests.verify_valid_records(connection)

                print("\n--- INVALID RECORD TESTS ---")

                tests.verify_invalid_records(connection)

            finally:

                # Never commit synthetic records.
                transaction.rollback()

                print("\nOuter Test Transaction: ROLLED BACK")

        # Independently verify that test records are gone.

        print("\n--- CLEANUP VERIFICATION ---")

        with database.engine.connect() as connection:

            tests.verify_cleanup(connection)

    except AssertionError as exc:

        print("\nTest Assertion Failed:", str(exc))

        raise SystemExit(1) from None

    except SQLAlchemyError as exc:

        print("\nDatabase Test Error:", type(exc).__name__)

        sqlstate = getattr(
            getattr(exc, "orig", None),
            "sqlstate",
            None
        )

        if sqlstate:
            print("SQLSTATE:", sqlstate)

        raise SystemExit(1) from None

    except Exception as exc:

        print("\nUnexpected Error Type:", type(exc).__name__)

        raise SystemExit(1) from None

    finally:

        if database is not None:

            database.dispose()

            print("Database Engine Disposed: YES")

    passed_count = sum(tests.checks.values())

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL DATABASE CONSTRAINT TEST SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {passed_count}/24")
    print(f"Checks Failed or Incomplete: {24 - passed_count}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if passed_count != 24:

        print("Database Constraint Verification: FAILED")

        raise SystemExit(1)

    print("Database Constraint Verification: PASSED")
    print("ALL 24 LIVE DATABASE CHECKS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    main()
