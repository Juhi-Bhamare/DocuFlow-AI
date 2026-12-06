# DOCUFLOW AI - APPLICATION LIFECYCLE REGRESSION TESTS

import unittest

from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from sqlalchemy.exc import SQLAlchemyError

from backend.app.main import create_app

from backend.app.services.api_config import APISettings

from backend.app.services.database_connection import (
    DatabaseConnection
)

from backend.app.services.file_storage import (
    FileStorageService
)

from backend.app.services.auth_service_container import (
    AuthenticationServices
)


# ==========================================
# 1. APPLICATION LIFECYCLE TESTS
# ==========================================

class ApplicationLifecycleTests(
    unittest.IsolatedAsyncioTestCase
):

    def setUp(self):

        self.settings = APISettings(
            app_env="test"
        )

        self.database = MagicMock(
            spec=DatabaseConnection
        )

        self.storage = MagicMock(
            spec=FileStorageService
        )

        self.auth_services = MagicMock(
            spec=AuthenticationServices
        )

        self.auth_services.database = self.database

        self.database_factory = MagicMock(
            return_value=self.database
        )

        self.storage_factory = MagicMock(
            return_value=self.storage
        )

        self.auth_factory = MagicMock(
            return_value=self.auth_services
        )

        self.app = create_app(
            settings=self.settings,
            database_factory=self.database_factory,
            storage_factory=self.storage_factory,
            auth_factory=self.auth_factory
        )

    # ======================================
    # 2. TEST HELPERS
    # ======================================

    def lifespan(self):

        return self.app.router.lifespan_context(
            self.app
        )

    def assert_state_cleared(self):

        self.assertIsNone(
            self.app.state.database
        )

        self.assertIsNone(
            self.app.state.storage
        )

        self.assertIsNone(
            self.app.state.auth_services
        )

    # ======================================
    # 3. DEFERRED INITIALIZATION
    # ======================================

    async def test_initial_state_is_empty(self):

        self.assert_state_cleared()

        self.database_factory.assert_not_called()

        self.storage_factory.assert_not_called()

        self.auth_factory.assert_not_called()

    # ======================================
    # 4. SUCCESSFUL STARTUP AND SHUTDOWN
    # ======================================

    async def test_successful_startup_and_shutdown(self):

        async with self.lifespan():

            self.assertIs(
                self.app.state.database,
                self.database
            )

            self.assertIs(
                self.app.state.storage,
                self.storage
            )

            self.assertIs(
                self.app.state.auth_services,
                self.auth_services
            )

            self.database_factory.assert_called_once_with()

            self.storage_factory.assert_called_once_with()

            self.auth_factory.assert_called_once_with(
                self.database
            )

            self.database.dispose.assert_not_called()

        self.database.dispose.assert_called_once_with()

        self.assert_state_cleared()

    # ======================================
    # 5. INITIALIZATION ORDER
    # ======================================

    async def test_initialization_order(self):

        operations = []

        def initialize_database():

            operations.append("database")

            return self.database

        def initialize_storage():

            operations.append("storage")

            self.assertIs(
                self.app.state.database,
                self.database
            )

            return self.storage

        def initialize_authentication(database):

            operations.append("authentication")

            self.assertIs(
                database,
                self.database
            )

            self.assertIs(
                self.app.state.storage,
                self.storage
            )

            return self.auth_services

        self.database_factory.side_effect = (
            initialize_database
        )

        self.storage_factory.side_effect = (
            initialize_storage
        )

        self.auth_factory.side_effect = (
            initialize_authentication
        )

        async with self.lifespan():

            self.assertEqual(
                operations,
                [
                    "database",
                    "storage",
                    "authentication"
                ]
            )

    # ======================================
    # 6. DATABASE INITIALIZATION FAILURE
    # ======================================

    async def test_database_initialization_failure(self):

        self.database_factory.side_effect = (
            RuntimeError(
                "SYNTHETIC_DATABASE_FAILURE"
            )
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "SYNTHETIC_DATABASE_FAILURE"
        ):

            async with self.lifespan():

                self.fail(
                    "Startup must not succeed."
                )

        self.storage_factory.assert_not_called()

        self.auth_factory.assert_not_called()

        self.assert_state_cleared()

    # ======================================
    # 7. STORAGE INITIALIZATION FAILURE
    # ======================================

    async def test_storage_failure_disposes_database(self):

        self.storage_factory.side_effect = (
            RuntimeError(
                "SYNTHETIC_STORAGE_FAILURE"
            )
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "SYNTHETIC_STORAGE_FAILURE"
        ):

            async with self.lifespan():

                self.fail(
                    "Startup must not succeed."
                )

        self.auth_factory.assert_not_called()

        self.database.dispose.assert_called_once_with()

        self.assert_state_cleared()

    # ======================================
    # 8. AUTHENTICATION INITIALIZATION FAILURE
    # ======================================

    async def test_authentication_failure_prevents_startup(self):

        self.auth_factory.side_effect = (
            RuntimeError(
                "SYNTHETIC_AUTH_FAILURE"
            )
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "SYNTHETIC_AUTH_FAILURE"
        ):

            async with self.lifespan():

                self.fail(
                    "Startup must not succeed."
                )

        self.database.dispose.assert_called_once_with()

        self.assert_state_cleared()

    # ======================================
    # 9. INVALID AUTHENTICATION CONTAINER
    # ======================================

    async def test_invalid_container_rejected(self):

        self.auth_factory.return_value = object()

        with self.assertRaisesRegex(
            RuntimeError,
            "Invalid authentication service container"
        ):

            async with self.lifespan():

                self.fail(
                    "Startup must not succeed."
                )

        self.database.dispose.assert_called_once_with()

        self.assert_state_cleared()

    # ======================================
    # 10. DATABASE CONNECTION MISMATCH
    # ======================================

    async def test_mismatched_database_rejected(self):

        self.auth_services.database = MagicMock(
            spec=DatabaseConnection
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "Authentication database mismatch"
        ):

            async with self.lifespan():

                self.fail(
                    "Startup must not succeed."
                )

        self.database.dispose.assert_called_once_with()

        self.assert_state_cleared()

    # ======================================
    # 11. RUNTIME FAILURE CLEANUP
    # ======================================

    async def test_runtime_failure_cleans_resources(self):

        with self.assertRaisesRegex(
            RuntimeError,
            "SYNTHETIC_RUNTIME_FAILURE"
        ):

            async with self.lifespan():

                raise RuntimeError(
                    "SYNTHETIC_RUNTIME_FAILURE"
                )

        self.database.dispose.assert_called_once_with()

        self.assert_state_cleared()

    # ======================================
    # 12. DATABASE DISPOSAL FAILURE
    # ======================================

    async def test_disposal_failure_clears_state(self):

        self.database.dispose.side_effect = (
            RuntimeError(
                "SYNTHETIC_DISPOSAL_FAILURE"
            )
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "SYNTHETIC_DISPOSAL_FAILURE"
        ):

            async with self.lifespan():

                self.assertIsNotNone(
                    self.app.state.auth_services
                )

        self.database.dispose.assert_called_once_with()

        self.assert_state_cleared()

    # ======================================
    # 13. REPEATED APPLICATION LIFECYCLES
    # ======================================

    async def test_repeated_startup_and_shutdown(self):

        for _ in range(2):

            async with self.lifespan():

                self.assertIs(
                    self.app.state.auth_services,
                    self.auth_services
                )

            self.assert_state_cleared()

        self.assertEqual(
            self.database_factory.call_count,
            2
        )

        self.assertEqual(
            self.auth_factory.call_count,
            2
        )

        self.assertEqual(
            self.database.dispose.call_count,
            2
        )


# ==========================================
# 14. EXISTING HTTP ENDPOINT REGRESSION TESTS
# ==========================================

class ApplicationEndpointTests(unittest.TestCase):

    def setUp(self):

        self.database = MagicMock(
            spec=DatabaseConnection
        )

        self.database.session_factory = MagicMock()

        self.session = (
            self.database.session_factory
            .return_value
            .__enter__
            .return_value
        )

        self.session.execute.return_value.scalar_one.return_value = (
            1
        )

        self.storage = MagicMock(
            spec=FileStorageService
        )

        self.auth_services = MagicMock(
            spec=AuthenticationServices
        )

        self.auth_services.database = self.database

        self.app = create_app(
            settings=APISettings(
                app_env="test"
            ),
            database_factory=lambda: self.database,
            storage_factory=lambda: self.storage,
            auth_factory=lambda database: self.auth_services
        )

    # ======================================
    # ROOT ENDPOINT
    # ======================================

    def test_root_endpoint_preserved(self):

        with TestClient(self.app) as client:

            response = client.get("/")

            self.assertEqual(
                response.status_code,
                200
            )

            self.assertEqual(
                response.json()["application"],
                "DocuFlow AI"
            )

            self.assertEqual(
                response.json()["status"],
                "running"
            )

    # ======================================
    # LIVENESS ENDPOINT
    # ======================================

    def test_liveness_endpoint_preserved(self):

        with TestClient(self.app) as client:

            response = client.get(
                "/api/v1/health/live"
            )

            self.assertEqual(
                response.status_code,
                200
            )

            self.assertEqual(
                response.json(),
                {"status": "alive"}
            )

    # ======================================
    # READINESS ENDPOINT
    # ======================================

    def test_readiness_with_available_database(self):

        with TestClient(self.app) as client:

            response = client.get(
                "/api/v1/health/ready"
            )

            self.assertEqual(
                response.status_code,
                200
            )

            self.assertEqual(
                response.json(),
                {
                    "status": "ready",
                    "database": "available"
                }
            )

    def test_readiness_with_unavailable_database(self):

        self.session.execute.side_effect = (
            SQLAlchemyError(
                "SYNTHETIC_PRIVATE_DATABASE_ERROR"
            )
        )

        with TestClient(self.app) as client:

            response = client.get(
                "/api/v1/health/ready"
            )

            self.assertEqual(
                response.status_code,
                503
            )

            self.assertEqual(
                response.json(),
                {
                    "status": "not_ready",
                    "database": "unavailable"
                }
            )

            self.assertNotIn(
                "SYNTHETIC_PRIVATE_DATABASE_ERROR",
                response.text
            )

    # ======================================
    # EXISTING DOCUMENT ROUTES
    # ======================================

    def test_document_routes_preserved(self):

        with TestClient(self.app) as client:

            response = client.get(
                "/openapi.json"
            )

            self.assertEqual(
                response.status_code,
                200
            )

            paths = response.json()["paths"]

            expected = (
                (
                    "/api/v1/documents/upload",
                    "post"
                ),
                (
                    "/api/v1/documents",
                    "get"
                ),
                (
                    "/api/v1/documents/{document_id}",
                    "get"
                ),
                (
                    "/api/v1/documents/{document_id}/process",
                    "post"
                ),
                (
                    "/api/v1/documents/{document_id}/financial",
                    "get"
                ),
                (
                    "/api/v1/documents/{document_id}/history",
                    "get"
                )
            )

            for path, method in expected:

                with self.subTest(
                    path=path,
                    method=method
                ):

                    self.assertIn(
                        path,
                        paths
                    )

                    self.assertIn(
                        method,
                        paths[path]
                    )

    # ======================================
    # HTTP CLIENT SHUTDOWN CLEANUP
    # ======================================

    def test_http_client_shutdown_cleans_state(self):

        with TestClient(self.app) as client:

            response = client.get("/")

            self.assertEqual(
                response.status_code,
                200
            )

            self.assertIsNotNone(
                self.app.state.auth_services
            )

        self.assertIsNone(
            self.app.state.database
        )

        self.assertIsNone(
            self.app.state.storage
        )

        self.assertIsNone(
            self.app.state.auth_services
        )

        self.database.dispose.assert_called_once_with()


# ==========================================
# 15. RUN REGRESSION TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - APPLICATION LIFECYCLE TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL APPLICATION LIFECYCLE TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Deferred initialization: VERIFIED")
    print("Application startup: VERIFIED")
    print("Initialization order: VERIFIED")
    print("Database initialization failure: HANDLED")
    print("Storage initialization failure: HANDLED")
    print("Authentication initialization failure: HANDLED")
    print("Invalid authentication container: REJECTED")
    print("Database connection mismatch: REJECTED")
    print("Runtime failure cleanup: VERIFIED")
    print("Disposal failure cleanup: VERIFIED")
    print("Repeated application lifecycles: VERIFIED")
    print("Existing health endpoints: VERIFIED")
    print("Unavailable database readiness: VERIFIED")
    print("Existing document route registration: VERIFIED")
    print("Shutdown state cleanup: VERIFIED")
    print("Application Lifecycle Tests: PASSED")
    print("=" * 65)