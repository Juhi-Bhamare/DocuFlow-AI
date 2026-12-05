# DOCUFLOW AI - UPLOAD REQUEST SIZE PROTECTION

from starlette.types import (
    ASGIApp,
    Scope,
    Receive,
    Send,
    Message
)

from .api_errors import build_error_response


# ==========================================
# 1. UPLOAD LIMITS
# ==========================================

MAX_PDF_SIZE_BYTES = 10 * 1024 * 1024

MAX_UPLOAD_REQUEST_BYTES = 11 * 1024 * 1024

UPLOAD_PATH = "/api/v1/documents/upload"

REPLAY_CHUNK_SIZE = 64 * 1024


# ==========================================
# 2. UPLOAD SIZE MIDDLEWARE
# ==========================================

class UploadSizeLimitMiddleware:

    def __init__(
        self,
        app: ASGIApp,
        max_bytes: int = MAX_UPLOAD_REQUEST_BYTES
    ):

        if type(max_bytes) is not int or max_bytes <= 0:

            raise ValueError(
                "Invalid upload request size limit."
            )

        self.app = app
        self.max_bytes = max_bytes

    async def reject_request(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        status_code: int
    ):

        if status_code == 413:

            response = build_error_response(
                status_code=413,
                error_code="FILE_TOO_LARGE",
                message="The upload request exceeds the permitted size."
            )

        else:

            response = build_error_response(
                status_code=400,
                error_code="BAD_REQUEST",
                message="Invalid request content length."
            )

        await response(scope, receive, send)

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send
    ):

        # Apply the limit only to PDF upload requests.

        if (
            scope["type"] != "http"
            or scope.get("method") != "POST"
            or scope.get("path") not in (
                UPLOAD_PATH,
                UPLOAD_PATH + "/"
            )
        ):

            await self.app(scope, receive, send)
            return

        # ==================================
        # 3. CHECK CONTENT-LENGTH HEADER
        # ==================================

        lengths = [
            value
            for name, value in scope.get("headers", [])
            if name.lower() == b"content-length"
        ]

        declared_size = None

        # Reject ambiguous content-length headers.

        if len(lengths) > 1:

            await self.reject_request(
                scope, receive, send, 400
            )

            return

        if lengths:

            raw_length = lengths[0]

            if not raw_length.isdigit():

                await self.reject_request(
                    scope, receive, send, 400
                )

                return

            normalized = raw_length.lstrip(b"0") or b"0"

            maximum = str(self.max_bytes).encode("ascii")

            # Check large values without converting
            # arbitrarily long strings into integers.

            if (
                len(normalized) > len(maximum)
                or (
                    len(normalized) == len(maximum)
                    and normalized > maximum
                )
            ):

                await self.reject_request(
                    scope, receive, send, 413
                )

                return

            declared_size = int(normalized)

        # ==================================
        # 4. CHECK ACTUAL REQUEST BODY
        # ==================================

        body = bytearray()

        while True:

            message = await receive()

            # Stop processing disconnected uploads.

            if message["type"] == "http.disconnect":

                return

            if message["type"] != "http.request":

                raise RuntimeError(
                    "Unexpected HTTP request event."
                )

            chunk = message.get("body", b"")

            # Check size BEFORE adding the chunk
            # to our request buffer.

            if len(body) + len(chunk) > self.max_bytes:

                await self.reject_request(
                    scope, receive, send, 413
                )

                return

            body.extend(chunk)

            if not message.get("more_body", False):

                break

        # Reject mismatches between the declared
        # and actual request size.

        if (
            declared_size is not None
            and declared_size != len(body)
        ):

            await self.reject_request(
                scope, receive, send, 400
            )

            return

        # ==================================
        # 5. REPLAY VALIDATED REQUEST BODY
        # ==================================

        position = 0
        replay_finished = False

        async def replay_receive() -> Message:

            nonlocal position
            nonlocal replay_finished

            if replay_finished:

                return await receive()

            end = min(
                position + REPLAY_CHUNK_SIZE,
                len(body)
            )

            chunk = bytes(body[position:end])

            position = end

            replay_finished = position >= len(body)

            return {
                "type": "http.request",
                "body": chunk,
                "more_body": not replay_finished
            }

        # The request reaches FastAPI only after
        # its complete size has been validated.

        await self.app(
            scope,
            replay_receive,
            send
        )


# ==========================================
# 6. AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    import json
    import unittest

    from fastapi import FastAPI, UploadFile, File
    from fastapi.testclient import TestClient

    from .api_errors import register_exception_handlers
    from .request_tracking import register_request_tracking


    class UploadSizeTests(
        unittest.IsolatedAsyncioTestCase
    ):

        async def simulate(
            self,
            chunks,
            headers=None,
            path=UPLOAD_PATH,
            limit=16
        ):

            received = bytearray()
            sent = []
            calls = []

            events = iter([
                {
                    "type": "http.request",
                    "body": chunk,
                    "more_body": index < len(chunks) - 1
                }
                for index, chunk in enumerate(chunks)
            ])

            async def receive():

                return next(
                    events,
                    {"type": "http.disconnect"}
                )

            async def send(message):

                sent.append(message)

            async def downstream(
                scope,
                receive,
                send
            ):

                calls.append(True)

                while True:

                    message = await receive()

                    received.extend(
                        message.get("body", b"")
                    )

                    if not message.get(
                        "more_body", False
                    ):

                        break

                await send({
                    "type": "http.response.start",
                    "status": 200,
                    "headers": []
                })

                await send({
                    "type": "http.response.body",
                    "body": b"OK"
                })

            middleware = UploadSizeLimitMiddleware(
                downstream,
                max_bytes=limit
            )

            scope = {
                "type": "http",
                "method": "POST",
                "path": path,
                "headers": headers or []
            }

            await middleware(
                scope,
                receive,
                send
            )

            return sent, bytes(received), len(calls)

        async def test_valid_request_replayed(self):

            sent, received, calls = await self.simulate(
                [b"hello", b"world"],
                headers=[(b"content-length", b"10")]
            )

            self.assertEqual(sent[0]["status"], 200)
            self.assertEqual(received, b"helloworld")
            self.assertEqual(calls, 1)

        async def test_exact_size_boundary(self):

            sent, received, calls = await self.simulate(
                [b"a" * 16]
            )

            self.assertEqual(sent[0]["status"], 200)
            self.assertEqual(len(received), 16)
            self.assertEqual(calls, 1)

        async def test_oversized_content_length(self):

            sent, _, calls = await self.simulate(
                [b"a"],
                headers=[(b"content-length", b"17")]
            )

            self.assertEqual(sent[0]["status"], 413)
            self.assertEqual(calls, 0)

        async def test_oversized_streamed_body(self):

            sent, _, calls = await self.simulate(
                [b"a" * 10, b"b" * 7]
            )

            self.assertEqual(sent[0]["status"], 413)
            self.assertEqual(calls, 0)

            error = json.loads(sent[-1]["body"])

            self.assertEqual(
                error["error"]["code"],
                "FILE_TOO_LARGE"
            )

        async def test_underreported_content_length(self):

            sent, _, calls = await self.simulate(
                [b"a" * 17],
                headers=[(b"content-length", b"5")]
            )

            self.assertEqual(sent[0]["status"], 413)
            self.assertEqual(calls, 0)

        async def test_content_length_mismatch(self):

            sent, _, calls = await self.simulate(
                [b"hello"],
                headers=[(b"content-length", b"4")]
            )

            self.assertEqual(sent[0]["status"], 400)
            self.assertEqual(calls, 0)

        async def test_invalid_content_length(self):

            sent, _, calls = await self.simulate(
                [b"hello"],
                headers=[
                    (b"content-length", b"invalid")
                ]
            )

            self.assertEqual(sent[0]["status"], 400)
            self.assertEqual(calls, 0)

        async def test_duplicate_content_length(self):

            sent, _, calls = await self.simulate(
                [b"hello"],
                headers=[
                    (b"content-length", b"5"),
                    (b"content-length", b"5")
                ]
            )

            self.assertEqual(sent[0]["status"], 400)
            self.assertEqual(calls, 0)

        async def test_other_endpoint_unaffected(self):

            sent, received, calls = await self.simulate(
                [b"a" * 32],
                path="/api/v1/other"
            )

            self.assertEqual(sent[0]["status"], 200)
            self.assertEqual(len(received), 32)
            self.assertEqual(calls, 1)

        async def test_disconnected_upload(self):

            sent, _, calls = await self.simulate([])

            self.assertEqual(sent, [])
            self.assertEqual(calls, 0)


    class MultipartIntegrationTests(
        unittest.TestCase
    ):

        def setUp(self):

            app = FastAPI(debug=False)

            register_exception_handlers(app)

            app.add_middleware(
                UploadSizeLimitMiddleware,
                max_bytes=1024
            )

            register_request_tracking(app)

            self.endpoint_calls = 0

            @app.post(UPLOAD_PATH)
            async def upload(
                file: UploadFile = File(...)
            ):

                self.endpoint_calls += 1

                content = await file.read()

                return {
                    "size": len(content)
                }

            self.client = TestClient(app)

            self.client.__enter__()

            self.addCleanup(
                self.client.__exit__,
                None,
                None,
                None
            )

        def test_valid_multipart_upload(self):

            content = b"%PDF-1.7\nSynthetic PDF data"

            response = self.client.post(
                UPLOAD_PATH,
                files={
                    "file": (
                        "sample.pdf",
                        content,
                        "application/pdf"
                    )
                }
            )

            self.assertEqual(response.status_code, 200)

            self.assertEqual(
                response.json()["size"],
                len(content)
            )

            self.assertEqual(self.endpoint_calls, 1)

        def test_oversized_multipart_upload(self):

            response = self.client.post(
                UPLOAD_PATH,
                files={
                    "file": (
                        "large.pdf",
                        b"a" * 2048,
                        "application/pdf"
                    )
                }
            )

            self.assertEqual(response.status_code, 413)

            self.assertEqual(
                response.json()["error"]["code"],
                "FILE_TOO_LARGE"
            )

            self.assertIn(
                "x-request-id",
                response.headers
            )

            self.assertEqual(self.endpoint_calls, 0)


    unittest.main(verbosity=2)