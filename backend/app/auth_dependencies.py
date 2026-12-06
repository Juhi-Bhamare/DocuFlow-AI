# DOCUFLOW AI - AUTHENTICATION API DEPENDENCIES

import re

from ipaddress import ip_address, IPv6Address
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request

from fastapi.security import (
    HTTPBearer,
    HTTPAuthorizationCredentials
)

from .services.auth_service_container import (
    AuthenticationServices
)

from .services.access_token_service import (
    AuthenticatedPrincipal,
    InvalidAccessToken
)


# ==========================================
# 1. BEARER AUTHENTICATION CONFIGURATION
# ==========================================

bearer_scheme = HTTPBearer(
    scheme_name="AuthenticationBearer",
    description=(
        "Supply the registration or access token "
        "required by the endpoint."
    ),
    auto_error=False
)

BEARER_PATTERN = re.compile(
    r"(?i:bearer) ([0-9a-f]{64})",
    flags=re.ASCII
)


# ==========================================
# 2. GENERIC AUTHENTICATION ERROR
# ==========================================

def authentication_error() -> HTTPException:

    return HTTPException(
        status_code=401,
        detail="Invalid or expired authentication credential.",
        headers={
            "WWW-Authenticate": "Bearer"
        }
    )


# ==========================================
# 3. RETRIEVE SHARED AUTHENTICATION SERVICES
# ==========================================

def get_auth_services(
    request: Request
) -> AuthenticationServices:

    services = getattr(
        request.app.state,
        "auth_services",
        None
    )

    if not isinstance(
        services,
        AuthenticationServices
    ):

        raise HTTPException(
            status_code=503,
            detail="Authentication service is unavailable."
        )

    return services


AuthServicesDependency = Annotated[
    AuthenticationServices,
    Depends(get_auth_services)
]


# ==========================================
# 4. EXTRACT BEARER TOKEN
# ==========================================

def get_bearer_token(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme)
    ]
) -> str:

    # Reject missing or duplicate Authorization
    # headers rather than choosing one arbitrarily.

    authorization_headers = (
        request.headers.getlist(
            "authorization"
        )
    )

    if len(authorization_headers) != 1:

        raise authentication_error()

    if credentials is None:

        raise authentication_error()

    if credentials.scheme.lower() != "bearer":

        raise authentication_error()

    # Require the exact opaque token format.
    # Reject whitespace, commas and extra values.

    match = BEARER_PATTERN.fullmatch(
        authorization_headers[0]
    )

    if match is None:

        raise authentication_error()

    token = match.group(1)

    if credentials.credentials != token:

        raise authentication_error()

    return token


BearerToken = Annotated[
    str,
    Depends(get_bearer_token)
]


# ==========================================
# 5. AUTHENTICATE ACCESS TOKEN
# ==========================================

def get_authenticated_principal(
    access_token: BearerToken,
    services: AuthServicesDependency
) -> AuthenticatedPrincipal:

    try:

        return services.access_tokens.authenticate(
            access_token
        )

    except InvalidAccessToken:

        raise authentication_error() from None


AuthenticatedUser = Annotated[
    AuthenticatedPrincipal,
    Depends(get_authenticated_principal)
]


# ==========================================
# 6. RETRIEVE AUTHENTICATED USER ID
# ==========================================

def get_authenticated_user_id(
    principal: AuthenticatedUser
) -> UUID:

    # User identity must come from authenticated
    # credentials, never from client-supplied IDs.

    return principal.user_id


AuthenticatedUserID = Annotated[
    UUID,
    Depends(get_authenticated_user_id)
]


# ==========================================
# 7. TRUSTED CLIENT IP ADDRESS
# ==========================================

def get_client_ip(
    request: Request
) -> str:

    # Do not trust X-Forwarded-For, X-Real-IP,
    # or other client-supplied forwarding headers.
    #
    # Use the peer address provided by ASGI.

    if request.client is None:

        raise HTTPException(
            status_code=400,
            detail="Unable to identify client address."
        )

    host = request.client.host

    if (
        not isinstance(host, str)
        or len(host) > 64
        or "%" in host
    ):

        raise HTTPException(
            status_code=400,
            detail="Invalid client address."
        )

    try:

        address = ip_address(host)

    except ValueError:

        raise HTTPException(
            status_code=400,
            detail="Invalid client address."
        ) from None

    # Normalize IPv4-mapped IPv6 addresses so
    # they use the same rate-limit bucket as IPv4.

    if isinstance(address, IPv6Address):

        if address.ipv4_mapped is not None:

            return str(address.ipv4_mapped)

    return str(address)


ClientIP = Annotated[
    str,
    Depends(get_client_ip)
]


# ==========================================
# 8. AUTOMATED DEPENDENCY TESTS
# ==========================================

if __name__ == "__main__":

    import secrets
    import unittest

    from datetime import datetime, timedelta, timezone
    from unittest.mock import MagicMock
    from uuid import uuid4

    from fastapi import FastAPI


    class AuthenticationDependencyTests(
        unittest.TestCase
    ):

        def setUp(self):

            self.app = FastAPI()

            self.token = secrets.token_hex(32)

            self.services = MagicMock(
                spec=AuthenticationServices
            )

            self.services.access_tokens = MagicMock()

            self.app.state.auth_services = (
                self.services
            )

            now = datetime.now(timezone.utc)

            self.principal = AuthenticatedPrincipal(
                user_id=uuid4(),
                session_id=uuid4(),
                access_expires_at=(
                    now + timedelta(minutes=15)
                ),
                session_expires_at=(
                    now + timedelta(hours=24)
                )
            )

            self.services.access_tokens.authenticate.return_value = (
                self.principal
            )

        def request(
            self,
            headers=None,
            client=("192.0.2.10", 12345)
        ):

            return Request({
                "type": "http",
                "method": "GET",
                "scheme": "http",
                "path": "/test",
                "root_path": "",
                "query_string": b"",
                "headers": (
                    [] if headers is None else headers
                ),
                "client": client,
                "server": ("127.0.0.1", 8000),
                "app": self.app
            })

        def credentials(self):

            return HTTPAuthorizationCredentials(
                scheme="Bearer",
                credentials=self.token
            )

        # ==================================
        # SERVICE CONTAINER
        # ==================================

        def test_shared_container_retrieval(self):

            result = get_auth_services(
                self.request()
            )

            self.assertIs(
                result,
                self.services
            )

        def test_unavailable_container_rejected(self):

            for invalid in (None, object()):

                self.app.state.auth_services = invalid

                with self.assertRaises(
                    HTTPException
                ) as captured:

                    get_auth_services(
                        self.request()
                    )

                self.assertEqual(
                    captured.exception.status_code,
                    503
                )

        # ==================================
        # BEARER TOKEN EXTRACTION
        # ==================================

        def test_valid_bearer_token(self):

            for scheme in ("Bearer", "bearer", "BEARER"):

                request = self.request(
                    headers=[
                        (
                            b"authorization",
                            f"{scheme} {self.token}".encode()
                        )
                    ]
                )

                result = get_bearer_token(
                    request,
                    self.credentials()
                )

                self.assertTrue(
                    result == self.token
                )

        def test_missing_authorization_rejected(self):

            with self.assertRaises(
                HTTPException
            ) as captured:

                get_bearer_token(
                    self.request(),
                    None
                )

            self.assertEqual(
                captured.exception.status_code,
                401
            )

            self.assertEqual(
                captured.exception.headers[
                    "WWW-Authenticate"
                ],
                "Bearer"
            )

        def test_malformed_authorization_rejected(self):

            invalid_headers = (
                "Bearer invalid",
                "Bearer " + "a" * 63,
                "Bearer " + "a" * 65,
                "Bearer " + "A" * 64,
                "Basic " + self.token,
                "Bearer  " + self.token,
                "Bearer " + self.token + " ",
                "Bearer " + self.token + ",extra"
            )

            for value in invalid_headers:

                request = self.request(
                    headers=[
                        (
                            b"authorization",
                            value.encode()
                        )
                    ]
                )

                with self.assertRaises(
                    HTTPException
                ) as captured:

                    get_bearer_token(
                        request,
                        self.credentials()
                    )

                self.assertEqual(
                    captured.exception.status_code,
                    401
                )

        def test_duplicate_authorization_rejected(self):

            value = (
                f"Bearer {self.token}".encode()
            )

            request = self.request(
                headers=[
                    (b"authorization", value),
                    (b"authorization", value)
                ]
            )

            with self.assertRaises(
                HTTPException
            ) as captured:

                get_bearer_token(
                    request,
                    self.credentials()
                )

            self.assertEqual(
                captured.exception.status_code,
                401
            )

        def test_inconsistent_credentials_rejected(self):

            request = self.request(
                headers=[
                    (
                        b"authorization",
                        f"Bearer {self.token}".encode()
                    )
                ]
            )

            credentials = HTTPAuthorizationCredentials(
                scheme="Bearer",
                credentials=secrets.token_hex(32)
            )

            with self.assertRaises(HTTPException):

                get_bearer_token(
                    request,
                    credentials
                )

        # ==================================
        # AUTHENTICATED IDENTITY
        # ==================================

        def test_authenticated_principal(self):

            result = get_authenticated_principal(
                self.token,
                self.services
            )

            self.assertIs(
                result,
                self.principal
            )

            self.services.access_tokens.authenticate.assert_called_once_with(
                self.token
            )

        def test_invalid_access_token_returns_401(self):

            self.services.access_tokens.authenticate.side_effect = (
                InvalidAccessToken(
                    "Synthetic private authentication error."
                )
            )

            with self.assertRaises(
                HTTPException
            ) as captured:

                get_authenticated_principal(
                    self.token,
                    self.services
                )

            self.assertEqual(
                captured.exception.status_code,
                401
            )

            self.assertNotIn(
                self.token,
                captured.exception.detail
            )

            self.assertNotIn(
                "Synthetic private",
                captured.exception.detail
            )

        def test_database_failure_does_not_authenticate(self):

            self.services.access_tokens.authenticate.side_effect = (
                RuntimeError(
                    "Synthetic database failure."
                )
            )

            with self.assertRaises(RuntimeError):

                get_authenticated_principal(
                    self.token,
                    self.services
                )

        def test_authenticated_user_id(self):

            result = get_authenticated_user_id(
                self.principal
            )

            self.assertEqual(
                result,
                self.principal.user_id
            )

        # ==================================
        # CLIENT IP VALIDATION
        # ==================================

        def test_valid_client_ip(self):

            cases = (
                ("192.0.2.10", "192.0.2.10"),
                ("127.0.0.1", "127.0.0.1"),
                ("::1", "::1"),
                ("2001:0db8::1", "2001:db8::1")
            )

            for host, expected in cases:

                self.assertEqual(
                    get_client_ip(
                        self.request(
                            client=(host, 12345)
                        )
                    ),
                    expected
                )

        def test_ipv4_mapped_ipv6_normalization(self):

            request = self.request(
                client=(
                    "::ffff:192.0.2.10",
                    12345
                )
            )

            self.assertEqual(
                get_client_ip(request),
                "192.0.2.10"
            )

        def test_forwarded_headers_are_ignored(self):

            request = self.request(
                headers=[
                    (
                        b"x-forwarded-for",
                        b"198.51.100.25"
                    ),
                    (
                        b"x-real-ip",
                        b"203.0.113.25"
                    )
                ]
            )

            self.assertEqual(
                get_client_ip(request),
                "192.0.2.10"
            )

        def test_missing_or_invalid_client_ip(self):

            cases = (
                None,
                ("invalid-host", 12345),
                ("999.999.999.999", 12345),
                ("fe80::1%eth0", 12345)
            )

            for client in cases:

                with self.assertRaises(
                    HTTPException
                ) as captured:

                    get_client_ip(
                        self.request(client=client)
                    )

                self.assertEqual(
                    captured.exception.status_code,
                    400
                )

        # ==================================
        # FASTAPI DEPENDENCY COMPATIBILITY
        # ==================================

        def test_openapi_security_registration(self):

            @self.app.get("/protected")
            def protected(
                principal: AuthenticatedUser
            ):

                return {
                    "user_id": str(
                        principal.user_id
                    )
                }

            schema = self.app.openapi()

            security = schema[
                "components"
            ][
                "securitySchemes"
            ][
                "AuthenticationBearer"
            ]

            self.assertEqual(
                security["type"],
                "http"
            )

            self.assertEqual(
                security["scheme"],
                "bearer"
            )

            self.assertIn(
                {"AuthenticationBearer": []},
                schema["paths"]["/protected"]["get"][
                    "security"
                ]
            )


    unittest.main(verbosity=2)