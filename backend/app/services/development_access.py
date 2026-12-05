# DOCUFLOW AI - DEVELOPMENT ACCOUNT ACCESS

import re

from secrets import compare_digest
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request

from fastapi.security import (
    HTTPBearer,
    HTTPAuthorizationCredentials
)

from .api_config import APISettings
from .api_dependencies import get_database
from ..db.user_model import User


# ==========================================
# 1. BEARER TOKEN SECURITY SCHEME
# ==========================================

development_bearer = HTTPBearer(
    scheme_name="DevelopmentBearer",
    description="Temporary local development access token.",
    auto_error=False
)


# ==========================================
# 2. AUTHENTICATION ERROR
# ==========================================

def unauthorized() -> HTTPException:

    return HTTPException(
        status_code=401,
        detail="Valid development access is required.",
        headers={
            "WWW-Authenticate": "Bearer"
        }
    )


# ==========================================
# 3. VERIFY DEVELOPMENT ACCOUNT
# ==========================================

def get_development_account(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(development_bearer)
    ]
) -> UUID:

    settings = getattr(
        request.app.state,
        "settings",
        None
    )

    # Reject access if development authentication
    # has not been configured.

    if (
        not isinstance(settings, APISettings)
        or not settings.development_access_enabled
    ):

        raise HTTPException(
            status_code=503,
            detail="Development access is unavailable."
        )

    # Reject missing or ambiguous authorization.

    if (
        credentials is None
        or len(
            request.headers.getlist("authorization")
        ) != 1
    ):

        raise unauthorized()

    if credentials.scheme.lower() != "bearer":

        raise unauthorized()

    supplied_token = credentials.credentials

    # Validate format before comparing credentials.

    if re.fullmatch(
        r"[0-9a-f]{64}",
        supplied_token
    ) is None:

        raise unauthorized()

    expected_token = (
        settings.dev_access_token.get_secret_value()
    )

    # Use a timing-resistant comparison instead
    # of ordinary string equality.

    if not compare_digest(
        supplied_token,
        expected_token
    ):

        raise unauthorized()

    # The account identity comes exclusively from
    # trusted server configuration.

    account_id = settings.dev_account_id

    # Access PostgreSQL only after token verification.

    database = get_database(request)

    with database.session_factory() as session:

        account = session.get(
            User,
            account_id
        )

        if account is None:

            raise HTTPException(
                status_code=503,
                detail="Development account unavailable."
            )

    return account_id


# ==========================================
# 4. REUSABLE ACCOUNT DEPENDENCY
# ==========================================

DevelopmentAccount = Annotated[
    UUID,
    Depends(get_development_account)
]