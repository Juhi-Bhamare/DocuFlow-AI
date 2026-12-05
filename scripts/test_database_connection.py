# DOCUFLOW AI - LIVE DATABASE CONNECTION TEST

import time

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.services.database_config import (
    DatabaseConfigurationError
)

from backend.app.services.database_connection import (
    DatabaseConnection
)


# ==========================================
# 1. LIVE DATABASE CONNECTION TEST
# ==========================================

def main():

    print("=" * 65)
    print("DOCUFLOW AI - LIVE DATABASE CONNECTION TEST")
    print("=" * 65)

    database = None
    start_time = time.perf_counter()

    try:

        # Load private configuration and create the engine.
        database = DatabaseConnection()

        print("Configuration Loading: PASSED")
        print("SQLAlchemy Engine Creation: PASSED")

        # Open a real database session.
        with database.transaction() as session:

            # Execute a read-only SQL query.
            query = text("""
                SELECT
                    version() AS server_version,
                    current_database() AS database_name,
                    current_user AS username,
                    current_schema() AS schema_name,
                    current_setting('server_encoding')
                        AS server_encoding,
                    current_setting('client_encoding')
                        AS client_encoding,
                    current_setting('listen_addresses')
                        AS listen_addresses,
                    current_setting('application_name')
                        AS application_name,
                    rolsuper AS is_superuser,
                    rolcreatedb AS can_create_database,
                    rolcreaterole AS can_create_role,
                    rolreplication AS can_replicate,
                    rolbypassrls AS can_bypass_rls
                FROM pg_roles
                WHERE rolname = current_user
            """)

            # Convert the returned SQL row into a mapping.
            result = session.execute(query).mappings().one()

            print("\nLive PostgreSQL Connection: PASSED")

            print("\n" + "=" * 65)
            print("DATABASE CONNECTION INFORMATION")
            print("=" * 65)

            for key, value in result.items():

                label = key.replace("_", " ").title()

                print(f"{label}: {value}")

            # Verify the expected configuration.
            checks = {
                "Correct database": (
                    result["database_name"] == "docuflow_ai"
                ),
                "Correct application user": (
                    result["username"] == "docuflow_app"
                ),
                "Correct application schema": (
                    result["schema_name"] == "docuflow"
                ),
                "UTF-8 server encoding": (
                    result["server_encoding"] == "UTF8"
                ),
                "UTF-8 client encoding": (
                    result["client_encoding"] == "UTF8"
                ),
                "Localhost-only network access": (
                    result["listen_addresses"] == "localhost"
                ),
                "Application name configured": (
                    result["application_name"] == "DocuFlow AI"
                ),
                "No superuser privileges": (
                    result["is_superuser"] is False
                ),
                "No database creation privileges": (
                    result["can_create_database"] is False
                ),
                "No role creation privileges": (
                    result["can_create_role"] is False
                ),
                "No replication privileges": (
                    result["can_replicate"] is False
                ),
                "No RLS bypass privileges": (
                    result["can_bypass_rls"] is False
                )
            }

        # The transaction context has now exited.
        # Its session should be closed and its connection
        # returned to the connection pool.

        checks["Connection returned to pool"] = (
            database.engine.pool.checkedout() == 0
        )

        print("\n" + "=" * 65)
        print("CONFIGURATION AND SECURITY CHECKS")
        print("=" * 65)

        for name, passed in checks.items():

            status = "PASSED" if passed else "FAILED"

            print(f"{name}: {status}")

        passed_count = sum(checks.values())
        total_checks = len(checks)

        elapsed = time.perf_counter() - start_time

        print("\n" + "=" * 65)
        print("FINAL TEST SUMMARY")
        print("=" * 65)

        print(f"Checks Passed: {passed_count}/{total_checks}")

        print(
            f"Checks Failed: {total_checks - passed_count}"
        )

        print(f"Execution Time: {elapsed:.3f} seconds")

        if not all(checks.values()):

            print("Live Database Verification: FAILED")

            raise SystemExit(1)

        print("Live Database Verification: PASSED")

    except DatabaseConfigurationError as exc:

        print("\nConfiguration Error:", str(exc))

        raise SystemExit(1) from None

    except SQLAlchemyError as exc:

        # Avoid printing raw database errors because
        # they may contain sensitive information.
        print("\nDatabase Operation: FAILED")

        print("Error Type:", type(exc).__name__)

        original_error = getattr(exc, "orig", None)

        sqlstate = getattr(
            original_error,
            "sqlstate",
            None
        )

        if sqlstate:
            print("SQLSTATE:", sqlstate)

        raise SystemExit(1) from None

    finally:

        # Release pooled database connections.
        if database is not None:

            database.dispose()

            print("Database Engine Disposed: YES")

    print("\nALL LIVE DATABASE CHECKS PASSED")

    print("=" * 65)


# ==========================================
# 2. RUN THE LIVE CONNECTION TEST
# ==========================================

if __name__ == "__main__":

    main()