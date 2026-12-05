# DOCUFLOW AI - LIVE DATABASE SCHEMA INSPECTION

import time

from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.db.base import DATABASE_SCHEMA
from backend.app.db.model_registry import target_metadata

from backend.app.services.database_connection import (
    DatabaseConnection
)


EXPECTED_REVISION = "3a63078b09d2"


def main():

    print("=" * 65)
    print("DOCUFLOW AI - LIVE DATABASE SCHEMA INSPECTION")
    print("=" * 65)

    started = time.perf_counter()

    database = None
    checks = {}

    try:

        database = DatabaseConnection()

        with database.engine.connect() as connection:

            # Verify the database identity.

            identity = connection.execute(text("""
                SELECT
                    current_database() AS database_name,
                    current_user AS username,
                    current_schema() AS schema_name
            """)).mappings().one()

            if (
                identity["database_name"] != "docuflow_ai"
                or identity["username"] != "docuflow_app"
                or identity["schema_name"] != DATABASE_SCHEMA
            ):
                raise RuntimeError(
                    "Unexpected database identity."
                )

            print("Database Identity: VERIFIED")

            # SQLAlchemy Inspector reads the actual
            # database structure from PostgreSQL.

            inspector = inspect(connection)

            expected_tables = {
                table.name
                for table in target_metadata.tables.values()
            }

            actual_tables = set(
                inspector.get_table_names(
                    schema=DATABASE_SCHEMA
                )
            )

            checks["All application tables exist"] = (
                expected_tables.issubset(actual_tables)
            )

            checks["Migration tracking table exists"] = (
                "alembic_version" in actual_tables
            )

            checks["No unexpected tables"] = (
                actual_tables
                == expected_tables | {"alembic_version"}
            )

            if not checks["All application tables exist"]:
                raise RuntimeError(
                    "One or more application tables are missing."
                )

            # Count and inspect the live database objects.

            total_columns = 0
            total_primary_keys = 0
            total_foreign_keys = 0
            total_unique_constraints = 0
            total_check_constraints = 0
            total_explicit_indexes = 0

            print("\n" + "=" * 65)
            print("LIVE APPLICATION TABLES")
            print("=" * 65)

            for number, table_name in enumerate(
                sorted(expected_tables),
                start=1
            ):

                columns = inspector.get_columns(
                    table_name,
                    schema=DATABASE_SCHEMA
                )

                primary_key = inspector.get_pk_constraint(
                    table_name,
                    schema=DATABASE_SCHEMA
                )

                foreign_keys = inspector.get_foreign_keys(
                    table_name,
                    schema=DATABASE_SCHEMA
                )

                unique_constraints = (
                    inspector.get_unique_constraints(
                        table_name,
                        schema=DATABASE_SCHEMA
                    )
                )

                check_constraints = (
                    inspector.get_check_constraints(
                        table_name,
                        schema=DATABASE_SCHEMA
                    )
                )

                indexes = inspector.get_indexes(
                    table_name,
                    schema=DATABASE_SCHEMA
                )

                # PostgreSQL automatically creates indexes
                # for unique constraints. Exclude those
                # from our explicitly defined index count.

                explicit_indexes = [
                    index
                    for index in indexes
                    if not index.get("duplicates_constraint")
                ]

                primary_key_count = int(
                    bool(primary_key["constrained_columns"])
                )

                constraint_count = (
                    primary_key_count
                    + len(foreign_keys)
                    + len(unique_constraints)
                    + len(check_constraints)
                )

                total_columns += len(columns)
                total_primary_keys += primary_key_count
                total_foreign_keys += len(foreign_keys)

                total_unique_constraints += len(
                    unique_constraints
                )

                total_check_constraints += len(
                    check_constraints
                )

                total_explicit_indexes += len(
                    explicit_indexes
                )

                # Compare actual column names with
                # the SQLAlchemy model definition.

                model_table = target_metadata.tables[
                    f"{DATABASE_SCHEMA}.{table_name}"
                ]

                actual_column_names = {
                    column["name"]
                    for column in columns
                }

                expected_column_names = set(
                    model_table.columns.keys()
                )

                columns_match = (
                    actual_column_names
                    == expected_column_names
                )

                checks[f"{table_name}: column names"] = (
                    columns_match
                )

                print(
                    f"\n{number}. "
                    f"{DATABASE_SCHEMA}.{table_name}"
                )

                print("   Columns:", len(columns))
                print("   Constraints:", constraint_count)
                print("   Foreign Keys:", len(foreign_keys))

                print(
                    "   Explicit Indexes:",
                    len(explicit_indexes)
                )

                print(
                    "   Column Names:",
                    "MATCH" if columns_match else "MISMATCH"
                )

            # Verify the revision stored in PostgreSQL.

            revisions = connection.execute(text("""
                SELECT version_num
                FROM docuflow.alembic_version
            """)).scalars().all()

            checks["Correct migration revision"] = (
                revisions == [EXPECTED_REVISION]
            )

            total_constraints = (
                total_primary_keys
                + total_foreign_keys
                + total_unique_constraints
                + total_check_constraints
            )

            # Compare database totals against our
            # previously verified model registry.

            checks["Application table count"] = (
                len(expected_tables) == 8
            )

            checks["Application column count"] = (
                total_columns == 69
            )

            checks["Primary key count"] = (
                total_primary_keys == 8
            )

            checks["Foreign key count"] = (
                total_foreign_keys == 9
            )

            checks["Unique constraint count"] = (
                total_unique_constraints == 2
            )

            checks["Check constraint count"] = (
                total_check_constraints == 42
            )

            checks["Total constraint count"] = (
                total_constraints == 61
            )

            checks["Explicit index count"] = (
                total_explicit_indexes == 9
            )

            print("\n" + "=" * 65)
            print("LIVE DATABASE STRUCTURE SUMMARY")
            print("=" * 65)

            print("Database Schema:", DATABASE_SCHEMA)
            print("Total Database Tables:", len(actual_tables))

            print(
                "Application Tables:",
                len(actual_tables & expected_tables)
            )

            print("Application Columns:", total_columns)
            print("Primary Keys:", total_primary_keys)
            print("Foreign Keys:", total_foreign_keys)

            print(
                "Unique Constraints:",
                total_unique_constraints
            )

            print(
                "Check Constraints:",
                total_check_constraints
            )

            print("Total Constraints:", total_constraints)
            print("Explicit Indexes:", total_explicit_indexes)
            print("Migration Revisions:", ", ".join(revisions))

        checks["Connection returned to pool"] = (
            database.engine.pool.checkedout() == 0
        )

    except SQLAlchemyError as exc:

        print("\nDatabase Inspection: FAILED")
        print("Error Type:", type(exc).__name__)

        sqlstate = getattr(
            getattr(exc, "orig", None),
            "sqlstate",
            None
        )

        if sqlstate:
            print("SQLSTATE:", sqlstate)

        raise SystemExit(1) from None

    except Exception as exc:

        print("\nInspection Error Type:", type(exc).__name__)

        raise SystemExit(1) from None

    finally:

        if database is not None:
            database.dispose()

            print("\nDatabase Engine Disposed: YES")

    print("\n" + "=" * 65)
    print("DATABASE INSPECTION CHECKS")
    print("=" * 65)

    for name, passed in checks.items():

        status = "PASSED" if passed else "FAILED"

        print(f"{name}: {status}")

    passed_count = sum(checks.values())
    total_checks = len(checks)

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL INSPECTION SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {passed_count}/{total_checks}")
    print(f"Checks Failed: {total_checks - passed_count}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if not all(checks.values()):

        print("Live Database Schema Verification: FAILED")

        raise SystemExit(1)

    print("Live Database Schema Verification: PASSED")
    print("=" * 65)


if __name__ == "__main__":
    main()
