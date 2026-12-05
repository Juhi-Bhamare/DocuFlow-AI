# DOCUFLOW AI - DATABASE CONNECTION SERVICE

import unittest

from contextlib import contextmanager
from typing import Iterator
from unittest.mock import patch, MagicMock

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from .database_config import (
    DatabaseSettings,
    load_database_settings
)


# ==========================================
# 1. DATABASE CONNECTION SERVICE
# ==========================================

class DatabaseConnection:
    """Manage the database engine and sessions."""

    def __init__(
        self,
        settings: DatabaseSettings | None = None
    ):

        # Load validated settings when none are supplied.
        self.settings = (
            settings
            if settings is not None
            else load_database_settings()
        )

        # Create the SQLAlchemy engine.
        # Actual connections are opened when needed.

        self.engine = create_engine(
            self.settings.build_database_url(),

            # Maximum retained pooled connections.
            pool_size=self.settings.db_pool_size,

            # Additional temporary connections.
            max_overflow=self.settings.db_max_overflow,

            # Maximum wait for an available connection.
            pool_timeout=self.settings.db_pool_timeout,

            # Recycle old connections on checkout.
            pool_recycle=self.settings.db_pool_recycle,

            # Check pooled connections before reuse.
            pool_pre_ping=True,

            # Disable SQL query logging by default.
            echo=False,

            # Reduce sensitive parameter exposure.
            hide_parameters=True,

            connect_args={
                "connect_timeout": (
                    self.settings.db_connect_timeout
                ),
                "client_encoding": "UTF8",
                "application_name": "DocuFlow AI"
            }
        )

        # Factory for creating independent ORM sessions.

        self.session_factory = sessionmaker(
            bind=self.engine,
            class_=Session,
            autoflush=False,
            expire_on_commit=False
        )

    # ======================================
    # 2. TRANSACTION MANAGEMENT
    # ======================================

    @contextmanager
    def transaction(self) -> Iterator[Session]:
        """
        Provide a database session inside a transaction.

        Successful execution:
            Commit the transaction.

        Failed execution:
            Roll back the transaction.

        Always:
            Close the session.
        """

        with self.session_factory.begin() as session:

            yield session

    # ======================================
    # 3. CONNECTION CLEANUP
    # ======================================

    def dispose(self) -> None:
        """
        Dispose of the engine's connection pool.

        Call during application shutdown after
        active database sessions have finished.
        """

        self.engine.dispose()


# ==========================================
# 4. AUTOMATED TESTS
# ==========================================

class DatabaseConnectionTests(unittest.TestCase):

    def setUp(self):

        # Synthetic credentials only.
        # Never use real credentials in unit tests.

        self.settings = DatabaseSettings(
            db_password="synthetic_test_password"
        )

        self.database = DatabaseConnection(
            settings=self.settings
        )

        self.addCleanup(self.database.dispose)

    def test_engine_creation(self):

        self.assertIsNotNone(
            self.database.engine
        )

        self.assertEqual(
            self.database.engine.dialect.name,
            "postgresql"
        )

        self.assertEqual(
            self.database.engine.dialect.driver,
            "psycopg"
        )

    def test_engine_creation_is_lazy(self):

        # Creating an engine should not immediately
        # establish a network connection.

        with patch("psycopg.connect") as connect:

            database = DatabaseConnection(
                settings=self.settings
            )

            self.addCleanup(database.dispose)

            connect.assert_not_called()

    def test_connection_pool_configuration(self):

        pool = self.database.engine.pool

        self.assertEqual(pool.size(), 5)

        self.assertEqual(pool.timeout(), 30)

        self.assertEqual(pool.checkedout(), 0)

    def test_engine_configuration(self):

        # Verify that the validated settings are
        # passed correctly to SQLAlchemy.

        with patch(
            f"{DatabaseConnection.__module__}.create_engine"
        ) as engine_factory:

            DatabaseConnection(
                settings=self.settings
            )

            options = engine_factory.call_args.kwargs

            self.assertEqual(options["pool_size"], 5)

            self.assertEqual(options["max_overflow"], 5)

            self.assertEqual(options["pool_timeout"], 30)

            self.assertEqual(options["pool_recycle"], 1800)

            self.assertTrue(options["pool_pre_ping"])

            self.assertEqual(
                options["connect_args"]["connect_timeout"],
                10
            )

            self.assertEqual(
                options["connect_args"]["client_encoding"],
                "UTF8"
            )

    def test_database_url(self):

        url = self.database.engine.url

        self.assertEqual(url.host, "localhost")

        self.assertEqual(url.port, 5432)

        self.assertEqual(url.database, "docuflow_ai")

        self.assertEqual(url.username, "docuflow_app")

    def test_sensitive_information_protection(self):

        engine = self.database.engine

        self.assertFalse(engine.echo)

        self.assertTrue(engine.hide_parameters)

        self.assertNotIn(
            "synthetic_test_password",
            str(engine.url)
        )

        self.assertNotIn(
            "synthetic_test_password",
            repr(engine)
        )

    def test_session_factory(self):

        session = self.database.session_factory()

        try:

            self.assertIsInstance(session, Session)

            self.assertIs(
                session.get_bind(),
                self.database.engine
            )

            self.assertFalse(session.autoflush)

            self.assertFalse(session.expire_on_commit)

        finally:

            session.close()

    def test_transaction_success_delegation(self):

        factory = MagicMock()

        transaction_context = factory.begin.return_value

        expected_session = (
            transaction_context.__enter__.return_value
        )

        with patch.object(
            self.database,
            "session_factory",
            factory
        ):

            with self.database.transaction() as session:

                self.assertIs(
                    session,
                    expected_session
                )

        factory.begin.assert_called_once()

        transaction_context.__exit__.assert_called_once_with(
            None, None, None
        )

    def test_transaction_failure_delegation(self):

        factory = MagicMock()

        transaction_context = factory.begin.return_value

        transaction_context.__exit__.return_value = False

        with patch.object(
            self.database,
            "session_factory",
            factory
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Synthetic transaction failure"
            ):

                with self.database.transaction():

                    raise RuntimeError(
                        "Synthetic transaction failure"
                    )

        exit_args = (
            transaction_context.__exit__.call_args.args
        )

        self.assertIs(exit_args[0], RuntimeError)

    def test_engine_disposal(self):

        with patch.object(
            self.database.engine,
            "dispose"
        ) as dispose:

            self.database.dispose()

            dispose.assert_called_once()


# ==========================================
# 5. RUN AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)

    print("DOCUFLOW AI - DATABASE CONNECTION SERVICE TEST")

    print("=" * 65, flush=True)

    unittest.main(verbosity=2)
