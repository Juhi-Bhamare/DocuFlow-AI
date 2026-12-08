# DOCUFLOW AI - BROWSER AUTHENTICATION SECURITY

import re
import math

from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, Response

from .api_config import APISettings


# ==========================================
# 1. BROWSER SECURITY CONSTANTS
# ==========================================

REFRESH_COOKIE_NAME = "docuflow_refresh_token"

REFRESH_COOKIE_PATH = "/api/v1/auth"

REFRESH_COOKIE_SAMESITE = "strict"

MAX_REFRESH_COOKIE_AGE_SECONDS = 604800

TOKEN_PATTERN = re.compile(r"[0-9a-f]{64}")

LOCAL_HOSTS = frozenset({
    "localhost",
    "127.0.0.1",
    "::1"
})

LOCAL_FRONTEND_ORIGINS = frozenset({
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173"
})

UNSAFE_HTTP_METHODS = frozenset({
    "POST",
    "PUT",
    "PATCH",
    "DELETE"
})


# ==========================================
# 2. BROWSER SECURITY EXCEPTIONS
# ==========================================

def forbidden() -> HTTPException:

    return HTTPException(
        status_code=403,
        detail="Browser security validation failed."
    )


def unauthorized() -> HTTPException:

    return HTTPException(
        status_code=401,
        detail="Invalid authentication credential.",
        headers={
            "WWW-Authenticate": "Bearer"
        }
    )


# ==========================================
# 3. APPLICATION SETTINGS
# ==========================================

def get_browser_api_settings(
    request: Request
) -> APISettings:

    settings = getattr(
        request.app.state,
        "settings",
        None
    )

    if not isinstance(settings, APISettings):

        raise HTTPException(
            status_code=503,
            detail="Browser authentication is unavailable."
        )

    return settings


# ==========================================
# 4. ORIGIN VALIDATION
# ==========================================

def normalize_origin(origin: str) -> str:

    if (
        not isinstance(origin, str)
        or not origin
        or len(origin) > 512
        or origin != origin.strip()
        or any(
            ord(character) < 33
            or ord(character) > 126
            for character in origin
        )
    ):

        raise forbidden()

    try:

        parsed = urlsplit(origin)

        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
            or "?" in origin
            or "#" in origin
            or "\\" in origin
            or "%" in parsed.netloc
        ):

            raise forbidden()

        hostname = parsed.hostname.lower()

        port = parsed.port

        if ":" in hostname:

            hostname = f"[{hostname}]"

        default_port = (
            443
            if parsed.scheme == "https"
            else 80
        )

        port_suffix = ""

        if port is not None and port != default_port:

            port_suffix = f":{port}"

        return (
            f"{parsed.scheme}://"
            f"{hostname}"
            f"{port_suffix}"
        )

    except ValueError:

        raise forbidden() from None


# ==========================================
# 5. SECURE TRANSPORT POLICY
# ==========================================

def requires_secure_cookie(
    request: Request
) -> bool:

    settings = get_browser_api_settings(request)

    host_headers = request.headers.getlist("host")

    if len(host_headers) != 1:

        raise forbidden()

    hostname = request.url.hostname

    # The current application supports local
    # development and testing only.
    #
    # Reject non-local browser authentication
    # until production deployment is implemented.

    if hostname not in LOCAL_HOSTS:

        raise forbidden()

    if request.url.scheme == "https":

        return True

    if (
        request.url.scheme == "http"
        and settings.app_env in (
            "development",
            "test"
        )
        and request.client is not None
        and request.client.host in LOCAL_HOSTS
    ):

        return False

    raise forbidden()


# ==========================================
# 6. TRUSTED BROWSER ORIGINS
# ==========================================

def get_trusted_origins(
    request: Request
) -> frozenset[str]:

    settings = get_browser_api_settings(request)

    requires_secure_cookie(request)

    current_origin = normalize_origin(
        f"{request.url.scheme}://"
        f"{request.url.netloc}"
    )

    trusted_origins = {
        current_origin
    }

    if settings.app_env in (
        "development",
        "test"
    ):

        trusted_origins.update(
            LOCAL_FRONTEND_ORIGINS
        )

    return frozenset(trusted_origins)


# ==========================================
# 7. CSRF PROTECTION
# ==========================================

def validate_browser_request(
    request: Request,
    *,
    require_origin: bool = True
) -> None:

    trusted_origins = get_trusted_origins(
        request
    )

    if request.method.upper() not in UNSAFE_HTTP_METHODS:

        return

    origin_headers = request.headers.getlist(
        "origin"
    )

    if len(origin_headers) > 1:

        raise forbidden()

    fetch_site_headers = request.headers.getlist(
        "sec-fetch-site"
    )

    if len(fetch_site_headers) > 1:

        raise forbidden()

    if fetch_site_headers:

        if fetch_site_headers[0].lower() not in (
            "same-origin",
            "same-site",
            "none"
        ):

            raise forbidden()

    if not origin_headers:

        if require_origin:

            raise forbidden()

        return

    supplied_origin = normalize_origin(
        origin_headers[0]
    )

    if supplied_origin not in trusted_origins:

        raise forbidden()


# ==========================================
# 8. COOKIE EXPIRATION CALCULATION
# ==========================================

def calculate_refresh_cookie_age(
    session_expires_at: datetime,
    *,
    now: datetime | None = None
) -> int:

    if (
        not isinstance(session_expires_at, datetime)
        or session_expires_at.utcoffset() is None
    ):

        raise ValueError(
            "Invalid session expiration."
        )

    current_time = (
        now
        if now is not None
        else datetime.now(timezone.utc)
    )

    if (
        not isinstance(current_time, datetime)
        or current_time.utcoffset() is None
    ):

        raise ValueError(
            "Invalid current timestamp."
        )

    remaining_seconds = math.floor(
        (
            session_expires_at - current_time
        ).total_seconds()
    )

    if remaining_seconds <= 0:

        raise ValueError(
            "Authentication session has expired."
        )

    return min(
        remaining_seconds,
        MAX_REFRESH_COOKIE_AGE_SECONDS
    )


# ==========================================
# 9. SET REFRESH TOKEN COOKIE
# ==========================================

def set_refresh_cookie(
    request: Request,
    response: Response,
    *,
    refresh_token: str,
    session_expires_at: datetime,
    remember_me: bool
) -> None:

    if (
        not isinstance(refresh_token, str)
        or TOKEN_PATTERN.fullmatch(
            refresh_token
        ) is None
    ):

        raise ValueError(
            "Invalid refresh credential."
        )

    if type(remember_me) is not bool:

        raise ValueError(
            "Invalid Remember Me value."
        )

    secure = requires_secure_cookie(
        request
    )

    remaining_age = calculate_refresh_cookie_age(
        session_expires_at
    )

    # Standard login:
    # A session cookie without Max-Age.
    #
    # Remember Me:
    # Persistent cookie bounded by the server-side
    # session expiration.

    max_age = (
        remaining_age
        if remember_me
        else None
    )

    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=max_age,
        path=REFRESH_COOKIE_PATH,
        secure=secure,
        httponly=True,
        samesite=REFRESH_COOKIE_SAMESITE
    )

    response.headers["Cache-Control"] = "no-store"


# ==========================================
# 10. READ REFRESH TOKEN COOKIE
# ==========================================

def read_refresh_cookie(
    request: Request
) -> str:

    requires_secure_cookie(request)

    matching_values = []

    cookie_headers = request.headers.getlist(
        "cookie"
    )

    # Inspect the raw Cookie headers instead of
    # relying on a dictionary that may silently
    # collapse duplicate cookie names.

    for header in cookie_headers:

        for item in header.split(";"):

            name, separator, value = (
                item.strip().partition("=")
            )

            if name.strip() != REFRESH_COOKIE_NAME:

                continue

            if not separator:

                raise unauthorized()

            matching_values.append(
                value.strip()
            )

    if len(matching_values) != 1:

        raise unauthorized()

    refresh_token = matching_values[0]

    if TOKEN_PATTERN.fullmatch(
        refresh_token
    ) is None:

        raise unauthorized()

    return refresh_token


# ==========================================
# 11. REMOVE REFRESH TOKEN COOKIE
# ==========================================

def clear_refresh_cookie(
    request: Request,
    response: Response
) -> None:

    secure = requires_secure_cookie(
        request
    )

    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
        secure=secure,
        httponly=True,
        samesite=REFRESH_COOKIE_SAMESITE
    )

    response.headers["Cache-Control"] = "no-store"


# ==========================================
# 12. AUTOMATED BROWSER SECURITY TESTS
# ==========================================

if __name__ == "__main__":

    import secrets
    import unittest

    from datetime import timedelta

    from fastapi import FastAPI
    from fastapi.testclient import TestClient


    class BrowserAuthenticationSecurityTests(
        unittest.TestCase
    ):

        def setUp(self):

            self.application = FastAPI(
                debug=False
            )

            self.application.state.settings = (
                APISettings(
                    app_env="test"
                )
            )

            self.token = secrets.token_hex(32)

            self.expiration = (
                datetime.now(timezone.utc)
                + timedelta(hours=24)
            )

            @self.application.post("/api/v1/auth/login")
            def login(
                request: Request,
                response: Response
            ):

                validate_browser_request(
                    request
                )

                set_refresh_cookie(
                    request,
                    response,
                    refresh_token=self.token,
                    session_expires_at=self.expiration,
                    remember_me=False
                )

                return {"status": "ok"}

            @self.application.post("/api/v1/auth/remember")
            def remember(
                request: Request,
                response: Response
            ):

                validate_browser_request(
                    request
                )

                set_refresh_cookie(
                    request,
                    response,
                    refresh_token=self.token,
                    session_expires_at=self.expiration,
                    remember_me=True
                )

                return {"status": "ok"}

            @self.application.post("/api/v1/auth/refresh")
            def refresh(request: Request):

                validate_browser_request(
                    request
                )

                token = read_refresh_cookie(
                    request
                )

                return {
                    "valid": token == self.token
                }

            @self.application.post("/api/v1/auth/logout")
            def logout(
                request: Request,
                response: Response
            ):

                validate_browser_request(
                    request
                )

                clear_refresh_cookie(
                    request,
                    response
                )

                return {"status": "ok"}

            self.client = TestClient(
                self.application,
                base_url="http://localhost",
                client=("127.0.0.1", 12345)
            )

            self.addCleanup(
                self.client.close
            )

            self.headers = {
                "Origin": "http://localhost"
            }

        # ==================================
        # COOKIE CREATION
        # ==================================

        def test_standard_login_cookie(self):

            response = self.client.post(
                "/api/v1/auth/login",
                headers=self.headers
            )

            self.assertEqual(
                response.status_code,
                200
            )

            cookie = response.headers[
                "set-cookie"
            ].lower()

            self.assertIn(
                "httponly",
                cookie
            )

            self.assertIn(
                "samesite=strict",
                cookie
            )

            self.assertIn(
                "path=/api/v1/auth",
                cookie
            )

            self.assertNotIn(
                "max-age=",
                cookie
            )

            self.assertNotIn(
                "expires=",
                cookie
            )

            self.assertNotIn(
                "domain=",
                cookie
            )

            self.assertEqual(
                response.headers["cache-control"],
                "no-store"
            )

        def test_remember_me_cookie(self):

            response = self.client.post(
                "/api/v1/auth/remember",
                headers=self.headers
            )

            self.assertEqual(
                response.status_code,
                200
            )

            cookie = response.headers[
                "set-cookie"
            ]

            match = re.search(
                r"Max-Age=(\d+)",
                cookie,
                re.IGNORECASE
            )

            self.assertIsNotNone(match)

            self.assertGreater(
                int(match.group(1)),
                0
            )

            self.assertLessEqual(
                int(match.group(1)),
                86400
            )

        def test_refresh_token_not_in_json(self):

            response = self.client.post(
                "/api/v1/auth/login",
                headers=self.headers
            )

            self.assertEqual(
                response.status_code,
                200
            )

            self.assertNotIn(
                self.token,
                response.text
            )

        # ==================================
        # SECURE TRANSPORT
        # ==================================

        def test_local_http_allowed(self):

            response = self.client.post(
                "/api/v1/auth/login",
                headers=self.headers
            )

            self.assertEqual(
                response.status_code,
                200
            )

            self.assertNotIn(
                "; secure",
                response.headers[
                    "set-cookie"
                ].lower()
            )

        def test_https_requires_secure_cookie(self):

            with TestClient(
                self.application,
                base_url="https://localhost",
                client=("127.0.0.1", 12345)
            ) as client:

                response = client.post(
                    "/api/v1/auth/login",
                    headers={
                        "Origin": "https://localhost"
                    }
                )

            self.assertEqual(
                response.status_code,
                200
            )

            self.assertIn(
                "; secure",
                response.headers[
                    "set-cookie"
                ].lower()
            )

        def test_nonlocal_http_rejected(self):

            with TestClient(
                self.application,
                base_url="http://example.com",
                client=("192.0.2.10", 12345)
            ) as client:

                response = client.post(
                    "/api/v1/auth/login",
                    headers={
                        "Origin": "http://example.com"
                    }
                )

            self.assertEqual(
                response.status_code,
                403
            )

        def test_nonlocal_peer_rejected_on_http(self):

            with TestClient(
                self.application,
                base_url="http://localhost",
                client=("192.0.2.10", 12345)
            ) as client:

                response = client.post(
                    "/api/v1/auth/login",
                    headers=self.headers
                )

            self.assertEqual(
                response.status_code,
                403
            )

        # ==================================
        # CSRF PROTECTION
        # ==================================

        def test_trusted_frontend_origin(self):

            response = self.client.post(
                "/api/v1/auth/login",
                headers={
                    "Origin": "http://localhost:5173"
                }
            )

            self.assertEqual(
                response.status_code,
                200
            )

        def test_untrusted_origin_rejected(self):

            response = self.client.post(
                "/api/v1/auth/login",
                headers={
                    "Origin": "https://untrusted.example"
                }
            )

            self.assertEqual(
                response.status_code,
                403
            )

        def test_missing_origin_rejected(self):

            response = self.client.post(
                "/api/v1/auth/login"
            )

            self.assertEqual(
                response.status_code,
                403
            )

        def test_null_origin_rejected(self):

            response = self.client.post(
                "/api/v1/auth/login",
                headers={
                    "Origin": "null"
                }
            )

            self.assertEqual(
                response.status_code,
                403
            )

        def test_duplicate_origins_rejected(self):

            response = self.client.post(
                "/api/v1/auth/login",
                headers=[
                    ("Origin", "http://localhost"),
                    ("Origin", "http://localhost")
                ]
            )

            self.assertEqual(
                response.status_code,
                403
            )

        def test_cross_site_fetch_rejected(self):

            response = self.client.post(
                "/api/v1/auth/login",
                headers={
                    "Origin": "http://localhost",
                    "Sec-Fetch-Site": "cross-site"
                }
            )

            self.assertEqual(
                response.status_code,
                403
            )

        def test_origin_prefix_attack_rejected(self):

            response = self.client.post(
                "/api/v1/auth/login",
                headers={
                    "Origin":
                        "http://localhost.untrusted.example"
                }
            )

            self.assertEqual(
                response.status_code,
                403
            )

        def test_malformed_origins_rejected(self):

            invalid_origins = (
                "http://localhost/path",
                "http://localhost?",
                "http://localhost#",
                "http://user@localhost",
                "http://localhost:99999",
                "http://localhost http://example.com"
            )

            for origin in invalid_origins:

                with self.subTest(origin=origin):

                    response = self.client.post(
                        "/api/v1/auth/login",
                        headers={
                            "Origin": origin
                        }
                    )

                    self.assertEqual(
                        response.status_code,
                        403
                    )

        # ==================================
        # REFRESH COOKIE VALIDATION
        # ==================================

        def test_valid_refresh_cookie(self):

            login = self.client.post(
                "/api/v1/auth/login",
                headers=self.headers
            )

            self.assertEqual(
                login.status_code,
                200
            )

            response = self.client.post(
                "/api/v1/auth/refresh",
                headers=self.headers
            )

            self.assertEqual(
                response.status_code,
                200
            )

            self.assertTrue(
                response.json()["valid"]
            )

        def test_missing_refresh_cookie(self):

            response = self.client.post(
                "/api/v1/auth/refresh",
                headers=self.headers
            )

            self.assertEqual(
                response.status_code,
                401
            )

        def test_invalid_refresh_cookie(self):

            response = self.client.post(
                "/api/v1/auth/refresh",
                headers={
                    "Origin": "http://localhost",
                    "Cookie": (
                        f"{REFRESH_COOKIE_NAME}=invalid"
                    )
                }
            )

            self.assertEqual(
                response.status_code,
                401
            )

        def test_duplicate_refresh_cookies(self):

            response = self.client.post(
                "/api/v1/auth/refresh",
                headers={
                    "Origin": "http://localhost",
                    "Cookie": (
                        f"{REFRESH_COOKIE_NAME}={self.token}; "
                        f"{REFRESH_COOKIE_NAME}={self.token}"
                    )
                }
            )

            self.assertEqual(
                response.status_code,
                401
            )

        def test_refresh_requires_trusted_origin(self):

            response = self.client.post(
                "/api/v1/auth/refresh",
                headers={
                    "Origin": "https://untrusted.example",
                    "Cookie": (
                        f"{REFRESH_COOKIE_NAME}={self.token}"
                    )
                }
            )

            self.assertEqual(
                response.status_code,
                403
            )

        # ==================================
        # COOKIE REMOVAL
        # ==================================

        def test_logout_clears_cookie(self):

            self.client.post(
                "/api/v1/auth/login",
                headers=self.headers
            )

            response = self.client.post(
                "/api/v1/auth/logout",
                headers=self.headers
            )

            self.assertEqual(
                response.status_code,
                200
            )

            cookie = response.headers[
                "set-cookie"
            ].lower()

            self.assertIn(
                "max-age=0",
                cookie
            )

            self.assertIn(
                "path=/api/v1/auth",
                cookie
            )

            self.assertIn(
                "httponly",
                cookie
            )

            self.assertIn(
                "samesite=strict",
                cookie
            )

            refresh = self.client.post(
                "/api/v1/auth/refresh",
                headers=self.headers
            )

            self.assertEqual(
                refresh.status_code,
                401
            )

        # ==================================
        # EXPIRATION SECURITY
        # ==================================

        def test_cookie_age_calculation(self):

            now = datetime.now(timezone.utc)

            age = calculate_refresh_cookie_age(
                now + timedelta(hours=24),
                now=now
            )

            self.assertEqual(
                age,
                86400
            )

        def test_cookie_age_upper_bound(self):

            now = datetime.now(timezone.utc)

            age = calculate_refresh_cookie_age(
                now + timedelta(days=30),
                now=now
            )

            self.assertEqual(
                age,
                MAX_REFRESH_COOKIE_AGE_SECONDS
            )

        def test_expired_session_rejected(self):

            now = datetime.now(timezone.utc)

            with self.assertRaises(ValueError):

                calculate_refresh_cookie_age(
                    now - timedelta(seconds=1),
                    now=now
                )

        def test_naive_expiration_rejected(self):

            with self.assertRaises(ValueError):

                calculate_refresh_cookie_age(
                    datetime.now()
                )


    print("=" * 65)
    print("DOCUFLOW AI - BROWSER AUTHENTICATION SECURITY TESTS")
    print("=" * 65)

    unittest.main(verbosity=2)