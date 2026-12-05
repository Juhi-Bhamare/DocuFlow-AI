# DOCUFLOW AI - SAFE APPLICATION LOGGING

import json
import logging
import math

from datetime import datetime, timezone
from time import perf_counter
from uuid import UUID

from starlette.types import (
    ASGIApp,
    Scope,
    Receive,
    Send,
    Message
)


LOGGER_NAME = "docuflow.api"

ALLOWED_HTTP_METHODS = {
    "GET",
    "POST",
    "PUT",
    "PATCH",
    "DELETE",
    "HEAD",
    "OPTIONS",
    "CONNECT",
    "TRACE"
}

ALLOWED_EVENTS = {
    "request_completed",
    "request_failed"
}


# ==========================================
# 1. CONFIGURE APPLICATION LOGGER
# ==========================================

def configure_api_logger() -> logging.Logger:

    logger = logging.getLogger(LOGGER_NAME)

    logger.setLevel(logging.INFO)

    # Prevent duplicate messages from propagating
    # to the root logger.

    logger.propagate = False

    # Avoid installing duplicate handlers when
    # configuration is called multiple times.

    if not logger.handlers:

        handler = logging.StreamHandler()

        handler.setFormatter(
            logging.Formatter("%(message)s")
        )

        logger.addHandler(handler)

    return logger


# ==========================================
# 2. VALIDATE REQUEST IDENTIFIERS
# ==========================================

def sanitize_request_id(value) -> str | None:

    if not isinstance(value, str):

        return None

    try:

        parsed = UUID(value)

        if parsed.version != 4:

            return None

        if str(parsed) != value:

            return None

        return str(parsed)

    except (ValueError, TypeError):

        return None


# ==========================================
# 3. CREATE STRUCTURED LOG EVENTS
# ==========================================

def build_request_log(
    event: str,
    request_id: str | None,
    method: str,
    status_code: int | None,
    duration_ms: float
) -> dict:

    if event not in ALLOWED_EVENTS:

        raise ValueError("Unsupported log event.")

    safe_method = (
        method
        if isinstance(method, str)
        and method in ALLOWED_HTTP_METHODS
        else "UNKNOWN"
    )

    safe_status = (
        status_code
        if type(status_code) is int
        and 100 <= status_code <= 599
        else None
    )

    if (
        type(duration_ms) not in (int, float)
        or not math.isfinite(duration_ms)
        or duration_ms < 0
    ):

        raise ValueError("Invalid request duration.")

    return {
        "timestamp": datetime.now(
            timezone.utc
        ).isoformat(),

        "event": event,

        "request_id": sanitize_request_id(
            request_id
        ),

        "method": safe_method,

        "status_code": safe_status,

        "duration_ms": round(duration_ms, 3)
    }


# ==========================================
# 4. REQUEST LOGGING MIDDLEWARE
# ==========================================

class APILoggingMiddleware:

    def __init__(
        self,
        app: ASGIApp,
        logger: logging.Logger | None = None
    ):

        self.app = app

        self.logger = (
            logger
            if logger is not None
            else configure_api_logger()
        )

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send
    ):

        # Only record HTTP requests.

        if scope["type"] != "http":

            await self.app(scope, receive, send)
            return

        start_time = perf_counter()

        status_code = None

        response_completed = False

        event = "request_failed"

        async def capture_response(message: Message):

            nonlocal status_code
            nonlocal response_completed

            await send(message)

            if message["type"] == "http.response.start":

                status_code = message["status"]

            elif (
                message["type"] == "http.response.body"
                and not message.get("more_body", False)
            ):

                response_completed = True

        try:

            await self.app(
                scope,
                receive,
                capture_response
            )

            if response_completed:

                event = "request_completed"

        except Exception:

            # Preserve application error handling.
            # Never include raw exception text in logs.

            if status_code is None:

                status_code = 500

            raise

        finally:

            duration_ms = (
                perf_counter() - start_time
            ) * 1000

            request_id = scope.get(
                "state", {}
            ).get("request_id")

            payload = build_request_log(
                event=event,
                request_id=request_id,
                method=scope.get("method", "UNKNOWN"),
                status_code=status_code,
                duration_ms=duration_ms
            )

            message = json.dumps(
                payload,
                ensure_ascii=True,
                allow_nan=False
            )

            # Select an appropriate logging severity.

            if (
                event == "request_failed"
                or (
                    status_code is not None
                    and status_code >= 500
                )
            ):

                self.logger.error(message)

            elif (
                status_code is not None
                and status_code >= 400
            ):

                self.logger.warning(message)

            else:

                self.logger.info(message)


# ==========================================
# 5. AUTOMATED LOGGING TESTS
# ==========================================

if __name__ == "__main__":

    import io
    import unittest

    from uuid import uuid4

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from .api_errors import (
        register_exception_handlers
    )

    from .request_tracking import (
        register_request_tracking
    )


    class APILoggingTests(unittest.TestCase):

        def setUp(self):

            self.stream = io.StringIO()

            self.logger = logging.Logger(
                "docuflow.test",
                level=logging.INFO
            )

            self.logger.propagate = False

            handler = logging.StreamHandler(
                self.stream
            )

            handler.setFormatter(
                logging.Formatter("%(message)s")
            )

            self.logger.addHandler(handler)

            self.addCleanup(handler.close)

            app = FastAPI(debug=False)

            register_exception_handlers(app)

            app.add_middleware(
                APILoggingMiddleware,
                logger=self.logger
            )

            register_request_tracking(app)

            @app.get("/success")
            def success():

                return {"status": "ok"}

            @app.post("/submit/{filename}")
            def submit(
                filename: str,
                payload: dict
            ):

                return {"status": "accepted"}

            @app.get("/failure")
            def failure():

                raise RuntimeError(
                    "PRIVATE_DATABASE_PASSWORD"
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

        def read_logs(self):

            return [
                json.loads(line)
                for line in self.stream.getvalue().splitlines()
                if line.strip()
            ]

        def test_successful_request_logging(self):

            response = self.client.get("/success")

            self.assertEqual(
                response.status_code,
                200
            )

            logs = self.read_logs()

            self.assertEqual(len(logs), 1)

            self.assertEqual(
                logs[0]["event"],
                "request_completed"
            )

            self.assertEqual(
                logs[0]["status_code"],
                200
            )

        def test_request_id_correlation(self):

            response = self.client.get("/success")

            log = self.read_logs()[0]

            self.assertEqual(
                log["request_id"],
                response.headers["x-request-id"]
            )

        def test_request_duration(self):

            self.client.get("/success")

            log = self.read_logs()[0]

            self.assertGreaterEqual(
                log["duration_ms"],
                0
            )

        def test_not_found_logging(self):

            response = self.client.get(
                "/nonexistent"
            )

            self.assertEqual(
                response.status_code,
                404
            )

            log = self.read_logs()[0]

            self.assertEqual(
                log["status_code"],
                404
            )

        def test_internal_error_logging(self):

            response = self.client.get(
                "/failure"
            )

            self.assertEqual(
                response.status_code,
                500
            )

            logs = self.read_logs()

            self.assertEqual(len(logs), 1)

            self.assertEqual(
                logs[0]["event"],
                "request_failed"
            )

            self.assertEqual(
                logs[0]["status_code"],
                500
            )

            self.assertEqual(
                logs[0]["request_id"],
                response.headers["x-request-id"]
            )

            self.assertNotIn(
                "PRIVATE_DATABASE_PASSWORD",
                self.stream.getvalue()
            )

        def test_private_request_data_not_logged(self):

            response = self.client.post(
                "/submit/PRIVATE_INVOICE.pdf",
                params={
                    "token": "PRIVATE_QUERY_TOKEN"
                },
                headers={
                    "Authorization": "PRIVATE_AUTH_TOKEN"
                },
                json={
                    "invoice": "PRIVATE_FINANCIAL_DATA"
                }
            )

            self.assertEqual(
                response.status_code,
                200
            )

            log_text = self.stream.getvalue()

            for secret in (
                "PRIVATE_INVOICE",
                "PRIVATE_QUERY_TOKEN",
                "PRIVATE_AUTH_TOKEN",
                "PRIVATE_FINANCIAL_DATA"
            ):

                self.assertNotIn(secret, log_text)

        def test_invalid_request_id_sanitized(self):

            payload = build_request_log(
                event="request_completed",
                request_id="PRIVATE_INVALID_ID",
                method="GET",
                status_code=200,
                duration_ms=1.0
            )

            self.assertIsNone(
                payload["request_id"]
            )

        def test_unknown_method_sanitized(self):

            payload = build_request_log(
                event="request_completed",
                request_id=str(uuid4()),
                method="PRIVATE_METHOD",
                status_code=200,
                duration_ms=1.0
            )

            self.assertEqual(
                payload["method"],
                "UNKNOWN"
            )

        def test_invalid_duration_rejected(self):

            for duration in (
                -1,
                float("nan"),
                float("inf")
            ):

                with self.assertRaises(ValueError):

                    build_request_log(
                        event="request_completed",
                        request_id=str(uuid4()),
                        method="GET",
                        status_code=200,
                        duration_ms=duration
                    )

        def test_log_contains_only_allowed_fields(self):

            self.client.get("/success")

            payload = self.read_logs()[0]

            self.assertEqual(
                set(payload),
                {
                    "timestamp",
                    "event",
                    "request_id",
                    "method",
                    "status_code",
                    "duration_ms"
                }
            )

    unittest.main(verbosity=2)