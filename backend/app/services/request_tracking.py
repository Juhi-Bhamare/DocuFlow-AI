# DOCUFLOW AI - REQUEST ID TRACKING

from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Scope, Receive, Send, Message

from .api_errors import unexpected_exception_handler


REQUEST_ID_HEADER = "X-Request-ID"


# ==========================================
# 1. REQUEST TRACKING MIDDLEWARE
# ==========================================

class RequestTrackingMiddleware:

    def __init__(self, app: ASGIApp):

        self.app = app

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send
    ):

        # Only track HTTP requests.

        if scope["type"] != "http":

            await self.app(scope, receive, send)
            return

        # Generate a trusted server-side identifier.
        # Do not trust IDs supplied by clients.

        request_id = str(uuid4())

        scope.setdefault("state", {})
        scope["state"]["request_id"] = request_id

        async def send_with_request_id(message: Message):

            if message["type"] == "http.response.start":

                headers = MutableHeaders(scope=message)

                headers[REQUEST_ID_HEADER] = request_id

            await send(message)

        await self.app(
            scope,
            receive,
            send_with_request_id
        )


# ==========================================
# 2. UNEXPECTED ERROR TRACKING
# ==========================================

async def tracked_unexpected_exception_handler(
    request: Request,
    exception: Exception
) -> JSONResponse:

    # Reuse our centralized error response.

    response = await unexpected_exception_handler(
        request,
        exception
    )

    request_id = getattr(
        request.state,
        "request_id",
        None
    )

    # Unexpected errors can be handled outside the
    # request tracking middleware.

    if request_id is not None:

        response.headers[REQUEST_ID_HEADER] = request_id

    return response


# ==========================================
# 3. REGISTER REQUEST TRACKING
# ==========================================

def register_request_tracking(
    application: FastAPI
) -> None:

    application.add_middleware(
        RequestTrackingMiddleware
    )

    # Call this registration function after registering
    # the centralized exception handlers.

    application.add_exception_handler(
        Exception,
        tracked_unexpected_exception_handler
    )


# ==========================================
# 4. AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from uuid import UUID
    from fastapi.testclient import TestClient

    from .api_errors import register_exception_handlers

    class RequestTrackingTests(unittest.TestCase):

        def setUp(self):

            app = FastAPI(debug=False)

            register_exception_handlers(app)
            register_request_tracking(app)

            @app.get("/success")
            def success(request: Request):

                return {
                    "request_id": request.state.request_id
                }

            @app.get("/number/{value}")
            def number(value: int):

                return {"value": value}

            @app.get("/custom-header")
            def custom_header():

                return JSONResponse(
                    content={"status": "ok"},
                    headers={
                        REQUEST_ID_HEADER: "UNTRUSTED_ID"
                    }
                )

            @app.get("/failure")
            def failure():

                raise RuntimeError(
                    "PRIVATE_INTERNAL_ERROR"
                )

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

        def verify_request_id(self, response):

            request_id = response.headers.get(
                REQUEST_ID_HEADER
            )

            self.assertIsNotNone(request_id)

            parsed = UUID(request_id)

            self.assertEqual(parsed.version, 4)

            self.assertEqual(str(parsed), request_id)

            return request_id

        def test_successful_request_tracking(self):

            response = self.client.get("/success")

            self.assertEqual(response.status_code, 200)

            request_id = self.verify_request_id(response)

            self.assertEqual(
                response.json()["request_id"],
                request_id
            )

        def test_unique_request_identifiers(self):

            identifiers = {
                self.verify_request_id(
                    self.client.get("/success")
                )
                for _ in range(20)
            }

            self.assertEqual(len(identifiers), 20)

        def test_client_supplied_identifier_ignored(self):

            response = self.client.get(
                "/success",
                headers={
                    REQUEST_ID_HEADER: "FAKE_CLIENT_ID"
                }
            )

            request_id = self.verify_request_id(response)

            self.assertNotEqual(
                request_id,
                "FAKE_CLIENT_ID"
            )

        def test_untrusted_response_header_replaced(self):

            response = self.client.get("/custom-header")

            request_id = self.verify_request_id(response)

            self.assertNotEqual(
                request_id,
                "UNTRUSTED_ID"
            )

        def test_not_found_error_tracking(self):

            response = self.client.get("/nonexistent")

            self.assertEqual(response.status_code, 404)

            self.verify_request_id(response)

            self.assertEqual(
                response.json()["error"]["code"],
                "NOT_FOUND"
            )

        def test_validation_error_tracking(self):

            response = self.client.get("/number/invalid")

            self.assertEqual(response.status_code, 422)

            self.verify_request_id(response)

            self.assertEqual(
                response.json()["error"]["code"],
                "VALIDATION_ERROR"
            )

        def test_internal_error_tracking(self):

            response = self.client.get("/failure")

            self.assertEqual(response.status_code, 500)

            self.verify_request_id(response)

            self.assertEqual(
                response.json()["error"]["code"],
                "INTERNAL_SERVER_ERROR"
            )

            self.assertNotIn(
                "PRIVATE_INTERNAL_ERROR",
                response.text
            )

        def test_http_method_error_tracking(self):

            response = self.client.post("/success")

            self.assertEqual(response.status_code, 405)

            self.verify_request_id(response)

            self.assertIn(
                "GET",
                response.headers["allow"]
            )

    unittest.main(verbosity=2)