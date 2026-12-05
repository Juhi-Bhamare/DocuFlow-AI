# DOCUFLOW AI - DATABASE STORAGE AND TRANSACTION TEST

import sys
import time

from decimal import Decimal
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from backend.app.services.database_config import (
    DatabaseConfigurationError
)

from backend.app.services.database_connection import (
    DatabaseConnection
)


class IntentionalRollback(Exception):
    """Used to deliberately test transaction rollback."""


def main():

    print("=" * 65)
    print("DOCUFLOW AI - DATABASE STORAGE TEST")
    print("=" * 65)

    # Configure Unicode output in the Python terminal.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    database = None
    table_created = False
    checks = {}
    failed = False
    started = time.perf_counter()

    # Generate a unique test table name to avoid
    # interfering with existing application tables.
    table_name = f"storage_test_{uuid4().hex}"

    qualified_table = f'"docuflow"."{table_name}"'

    expected = {
        "id": 1,
        "english": "Invoice",
        "hindi": "\u091a\u093e\u0932\u093e\u0928",
        "marathi": "\u092a\u093e\u0935\u0924\u0940",
        "currency_symbol": "\u20b9",
        "amount": Decimal("11800.123456")
    }

    try:

        database = DatabaseConnection()

        # Prevent accidental execution against an
        # unexpected database or administrator account.
        with database.transaction() as session:

            identity = session.execute(text("""
                SELECT
                    current_database() AS database_name,
                    current_user AS username,
                    current_schema() AS schema_name
            """)).mappings().one()

            if (
                identity["database_name"] != "docuflow_ai"
                or identity["username"] != "docuflow_app"
                or identity["schema_name"] != "docuflow"
            ):
                raise RuntimeError(
                    "Unexpected database identity. Test stopped."
                )

        print("Database Identity: VERIFIED")
        print("Test Table:", table_name)

        # ==========================================
        # TEST 1: CREATE A TEST TABLE
        # ==========================================

        with database.transaction() as session:

            session.execute(text(f"""
                CREATE TABLE {qualified_table} (
                    id INTEGER PRIMARY KEY,
                    english TEXT NOT NULL,
                    hindi TEXT NOT NULL,
                    marathi TEXT NOT NULL,
                    currency_symbol TEXT NOT NULL,
                    amount NUMERIC(20, 6) NOT NULL
                )
            """))

        table_created = True

        checks["Table creation"] = True

        # ==========================================
        # TEST 2: INSERT MULTILINGUAL DATA
        # ==========================================

        insert_query = text(f"""
            INSERT INTO {qualified_table} (
                id,
                english,
                hindi,
                marathi,
                currency_symbol,
                amount
            )
            VALUES (
                :id,
                :english,
                :hindi,
                :marathi,
                :currency_symbol,
                :amount
            )
        """)

        with database.transaction() as session:

            session.execute(insert_query, expected)

        checks["Record insertion and commit"] = True

        # Dispose of the original connection pool.
        # Create a new engine to verify that the data
        # exists in PostgreSQL, not just Python memory.

        database.dispose()

        database = DatabaseConnection()

        # ==========================================
        # TESTS 3-8: DATA INTEGRITY AND PERSISTENCE
        # ==========================================

        with database.transaction() as session:

            stored = session.execute(
                text(f"""
                    SELECT
                        id,
                        english,
                        hindi,
                        marathi,
                        currency_symbol,
                        amount
                    FROM {qualified_table}
                    WHERE id = :record_id
                """),
                {"record_id": 1}
            ).mappings().one()

        checks["English text integrity"] = (
            stored["english"] == expected["english"]
        )

        checks["Hindi text integrity"] = (
            stored["hindi"] == expected["hindi"]
        )

        checks["Marathi text integrity"] = (
            stored["marathi"] == expected["marathi"]
        )

        checks["Currency symbol integrity"] = (
            stored["currency_symbol"]
            == expected["currency_symbol"]
        )

        checks["Exact Decimal precision"] = (
            isinstance(stored["amount"], Decimal)
            and stored["amount"] == expected["amount"]
        )

        checks["Persistence through new engine"] = (
            dict(stored) == expected
        )

        print("\n" + "=" * 65)
        print("RETRIEVED DATABASE RECORD")
        print("=" * 65)

        for field, value in stored.items():
            print(f"{field}: {value}")

        print(
            "Amount Python Type:",
            type(stored["amount"]).__name__
        )

        # ==========================================
        # TEST 9: ACTUAL TRANSACTION ROLLBACK
        # ==========================================

        rollback_record = {
            **expected,
            "id": 2
        }

        rollback_triggered = False

        try:

            with database.transaction() as session:

                session.execute(
                    insert_query,
                    rollback_record
                )

                # Also modify the committed record.
                session.execute(
                    text(f"""
                        UPDATE {qualified_table}
                        SET amount = :amount
                        WHERE id = :record_id
                    """),
                    {
                        "amount": Decimal("99999.000000"),
                        "record_id": 1
                    }
                )

                # Deliberately fail the transaction.
                raise IntentionalRollback()

        except IntentionalRollback:

            rollback_triggered = True

        # Both changes must have been rolled back.

        with database.transaction() as session:

            rollback_count = session.execute(
                text(f"""
                    SELECT COUNT(*)
                    FROM {qualified_table}
                    WHERE id = :record_id
                """),
                {"record_id": 2}
            ).scalar_one()

            original_amount = session.execute(
                text(f"""
                    SELECT amount
                    FROM {qualified_table}
                    WHERE id = :record_id
                """),
                {"record_id": 1}
            ).scalar_one()

        checks["Transaction rollback"] = (
            rollback_triggered
            and rollback_count == 0
            and original_amount == expected["amount"]
        )

        # ==========================================
        # TEST 10: UNIQUE CONSTRAINT
        # ==========================================

        duplicate_rejected = False

        try:

            with database.transaction() as session:

                # Record ID 1 already exists.
                session.execute(insert_query, expected)

        except IntegrityError as exc:

            sqlstate = getattr(
                exc.orig,
                "sqlstate",
                None
            )

            # PostgreSQL unique constraint violation.
            duplicate_rejected = sqlstate == "23505"

            print("\nDuplicate Primary Key SQLSTATE:", sqlstate)

        with database.transaction() as session:

            record_count = session.execute(
                text(f"""
                    SELECT COUNT(*)
                    FROM {qualified_table}
                """)
            ).scalar_one()

        checks["Unique constraint enforcement"] = (
            duplicate_rejected
            and record_count == 1
        )

        # ==========================================
        # TEST 11: CONNECTION POOL CLEANUP
        # ==========================================

        checks["Connection returned to pool"] = (
            database.engine.pool.checkedout() == 0
        )

    except DatabaseConfigurationError as exc:

        print("Configuration Error:", str(exc))
        failed = True

    except SQLAlchemyError as exc:

        # Avoid logging raw query parameters or secrets.
        print("Database Operation: FAILED")
        print("Error Type:", type(exc).__name__)

        sqlstate = getattr(
            getattr(exc, "orig", None),
            "sqlstate",
            None
        )

        if sqlstate:
            print("SQLSTATE:", sqlstate)

        failed = True

    except Exception as exc:

        print("Unexpected Error Type:", type(exc).__name__)
        failed = True

    finally:

        # ==========================================
        # TEST 12: REMOVE GENERATED TEST TABLE
        # ==========================================

        if database is not None:

            try:

                if table_created:

                    with database.transaction() as session:

                        session.execute(text(f"""
                            DROP TABLE {qualified_table}
                        """))

                    # Verify removal after commit.
                    with database.transaction() as session:

                        table_exists = session.execute(
                            text("""
                                SELECT EXISTS (
                                    SELECT 1
                                    FROM information_schema.tables
                                    WHERE table_schema = :schema
                                    AND table_name = :table
                                )
                            """),
                            {
                                "schema": "docuflow",
                                "table": table_name
                            }
                        ).scalar_one()

                    checks["Test table cleanup"] = (
                        not table_exists
                    )

            except SQLAlchemyError:

                checks["Test table cleanup"] = False

                print("Test Table Cleanup: FAILED")

                failed = True

            finally:

                database.dispose()

                print("Database Engine Disposed: YES")

    # ==========================================
    # FINAL TEST SUMMARY
    # ==========================================

    print("\n" + "=" * 65)
    print("DATABASE STORAGE TEST RESULTS")
    print("=" * 65)

    for name, passed in checks.items():

        status = "PASSED" if passed else "FAILED"

        print(f"{name}: {status}")

    passed_count = sum(checks.values())

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL TEST SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {passed_count}/12")
    print(f"Checks Failed or Incomplete: {12 - passed_count}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if failed or passed_count != 12:

        print("Database Storage Verification: FAILED")

        raise SystemExit(1)

    print("Database Storage Verification: PASSED")
    print("ALL 12 DATABASE STORAGE CHECKS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    main()
