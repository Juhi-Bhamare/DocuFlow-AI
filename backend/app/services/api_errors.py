# DOCUFLOW AI - CENTRALIZED API ERROR HANDLING

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from pydantic import BaseModel, ConfigDict

from sqlalchemy.exc import (
    OperationalError,
    TimeoutError as DatabaseTimeoutError
)

from starlette.exceptions import (
    HTTPException as StarletteHTTPException
)


# ==========================================
# 1. STANDARD ERROR RESPONSE SCHEMAS
# ==========================================

class ErrorInformation(BaseModel):

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class APIErrorResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    error: ErrorInformation


# ==========================================
# 2. SAFE HTTP ERROR MESSAGES
# ==========================================

HTTP_ERRORS = {
    400: (
        "BAD_REQUEST",
        "The request could not be processed."
    ),
    401: (
        "UNAUTHORIZED",
        "Authentication is required."
    ),
    403: (
        "FORBIDDEN",
        "Access to this resource is forbidden."
    ),
    404: (
        "NOT_FOUND",
        "The requested resource was not found."
    ),
    405: (
        "METHOD_NOT_ALLOWED",
        "This HTTP method is not allowed."
    ),
    409: (
        "CONFLICT",
        "The request conflicts with the current resource state."
    ),
    413: (
        "FILE_TOO_LARGE",
        "The uploaded content exceeds the permitted size."
    ),
    415: (
        "UNSUPPORTED_MEDIA_TYPE",
        "The supplied media type is not supported."
    ),
    422: (
        "VALIDATION_ERROR",
        "The request contains invalid or missing information."
    ),
    429: (
        "TOO_MANY_REQUESTS",
        "Too many requests. Please try again later."
    ),
    500: (
        "INTERNAL_SERVER_ERROR",
        "An unexpected server error occurred."
    ),
    503: (
        "SERVICE_UNAVAILABLE",
        "A required service is currently unavailable."
    )
}


# ==========================================
# 3. BUILD STANDARDIZED ERROR RESPONSE
# ==========================================

def build_error_response(
    status_code: int,
    error_code: str,
    message: str,
    headers: dict[str, str] | None = None
) -> JSONResponse:

    payload = APIErrorResponse(
        error=ErrorInformation(
            code=error_code,
            message=message
        )
    )

    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
        headers=headers
    )


# ==========================================
# 4. HTTP EXCEPTION HANDLER
# ==========================================

async def http_exception_handler(
    request: Request,
    exception: StarletteHTTPException
) -> JSONResponse:

    status_code = exception.status_code

    if not 400 <= status_code <= 599:
        status_code = 500

    error_code, message = HTTP_ERRORS.get(
        status_code,
        (
            "HTTP_ERROR",
            "The request could not be completed."
        )
    )

    # Preserve selected protocol-related headers.
    # Do not return arbitrary exception headers.

    allowed_headers = {
        "allow",
        "www-authenticate",
        "retry-after"
    }

    headers = {
        key: value
        for key, value in (exception.headers or {}).items()
        if key.lower() in allowed_headers
    }

    # Never return the raw exception detail.

    return build_error_response(
        status_code=status_code,
        error_code=error_code,
        message=message,
        headers=headers
    )


# ==========================================
# 5. REQUEST VALIDATION ERROR HANDLER
# ==========================================

async def validation_exception_handler(
    request: Request,
    exception: RequestValidationError
) -> JSONResponse:

    # Validation errors can contain submitted input.
    # Do not expose raw values in the response.

    return build_error_response(
        status_code=422,
        error_code="VALIDATION_ERROR",
        message=(
            "The request contains invalid "
            "or missing information."
        )
    )


# ==========================================
# 6. DATABASE EXCEPTION HANDLER
# ==========================================

async def database_exception_handler(
    request: Request,
    exception: Exception
) -> JSONResponse:

    return build_error_response(
        status_code=503,
        error_code="DATABASE_UNAVAILABLE",
        message="The database is temporarily unavailable."
    )


# ==========================================
# 7. UNEXPECTED EXCEPTION HANDLER
# ==========================================

async def unexpected_exception_handler(
    request: Request,
    exception: Exception
) -> JSONResponse:

    # Never return exception messages, stack traces,
    # database connection strings or file paths.

    return build_error_response(
        status_code=500,
        error_code="INTERNAL_SERVER_ERROR",
        message="An unexpected server error occurred."
    )


# ==========================================
# 8. REGISTER APPLICATION ERROR HANDLERS
# ==========================================

def register_exception_handlers(
    application: FastAPI
) -> None:

    application.add_exception_handler(
        StarletteHTTPException,
        http_exception_handler
    )

    application.add_exception_handler(
        RequestValidationError,
        validation_exception_handler
    )

    application.add_exception_handler(
        OperationalError,
        database_exception_handler
    )

    application.add_exception_handler(
        DatabaseTimeoutError,
        database_exception_handler
    )

    application.add_exception_handler(
        Exception,
        unexpected_exception_handler
    )


# ==========================================
# 9. AUTOMATED API ERROR HANDLING TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from fastapi import HTTPException
    from fastapi.testclient import TestClient

    class APIErrorHandlingTests(unittest.TestCase):

        def setUp(self):

            app = FastAPI(debug=False)

            register_exception_handlers(app)

            @app.get("/success")
            def success():
                return {"status": "ok"}

            @app.get("/number/{value}")
            def number(value: int):
                return {"value": value}

            @app.get("/conflict")
            def conflict():
                raise HTTPException(
                    status_code=409,
                    detail="PRIVATE_DOCUMENT_CONTENT"
                )

            @app.get("/unauthorized")
            def unauthorized():
                raise HTTPException(
                    status_code=401,
                    detail="PRIVATE_AUTH_INFORMATION",
                    headers={
                        "WWW-Authenticate": "Bearer"
                    }
                )

            @app.get("/database-failure")
            def database_failure():
                raise OperationalError(
                    None,
                    None,
                    Exception("PRIVATE_DATABASE_PASSWORD")
                )

            @app.get("/database-timeout")
            def database_timeout():
                raise DatabaseTimeoutError(
                    "PRIVATE_DATABASE_TIMEOUT"
                )

            @app.get("/unexpected-failure")
            def unexpected_failure():
                raise RuntimeError(
                    "PRIVATE_INTERNAL_FILE_PATH"
                )

            # Allow inspection of HTTP 500 responses
            # instead of raising server exceptions
            # directly inside the test client.

            self.client = TestClient(
                app,
                raise_server_exceptions=False
            )

            self.client.__enter__()

            self.addCleanup(
                self.client.__exit__,
                None,
                None,
                None
            )

        def verify_error(
            self,
            response,
            expected_status,
            expected_code
        ):

            self.assertEqual(
                response.status_code,
                expected_status
            )

            data = APIErrorResponse.model_validate(
                response.json()
            )

            self.assertEqual(
                data.error.code,
                expected_code
            )

            self.assertTrue(data.error.message)

            self.assertNotIn(
                "PRIVATE_",
                response.text
            )

        def test_successful_response_unchanged(self):

            response = self.client.get("/success")

            self.assertEqual(response.status_code, 200)

            self.assertEqual(
                response.json(),
                {"status": "ok"}
            )

        def test_resource_not_found(self):

            response = self.client.get(
                "/nonexistent"
            )

            self.verify_error(
                response, 404, "NOT_FOUND"
            )

        def test_invalid_http_method(self):

            response = self.client.post("/success")

            self.verify_error(
                response, 405, "METHOD_NOT_ALLOWED"
            )

            self.assertIn(
                "GET",
                response.headers["allow"]
            )

        def test_request_validation_failure(self):

            response = self.client.get(
                "/number/PRIVATE_INVALID_INPUT"
            )

            self.verify_error(
                response, 422, "VALIDATION_ERROR"
            )

        def test_conflict_error(self):

            response = self.client.get("/conflict")

            self.verify_error(
                response, 409, "CONFLICT"
            )

        def test_authentication_header_preserved(self):

            response = self.client.get(
                "/unauthorized"
            )

            self.verify_error(
                response, 401, "UNAUTHORIZED"
            )

            self.assertEqual(
                response.headers["www-authenticate"],
                "Bearer"
            )

        def test_database_failure(self):

            response = self.client.get(
                "/database-failure"
            )

            self.verify_error(
                response, 503, "DATABASE_UNAVAILABLE"
            )

        def test_database_timeout(self):

            response = self.client.get(
                "/database-timeout"
            )

            self.verify_error(
                response, 503, "DATABASE_UNAVAILABLE"
            )

        def test_unexpected_server_failure(self):

            response = self.client.get(
                "/unexpected-failure"
            )

            self.verify_error(
                response, 500, "INTERNAL_SERVER_ERROR"
            )

    unittest.main(verbosity=2)