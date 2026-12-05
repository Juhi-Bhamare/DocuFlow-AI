# DOCUFLOW AI - API DEPENDENCIES

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .database_connection import DatabaseConnection
from .file_storage import FileStorageService


# ==========================================
# 1. DATABASE CONNECTION DEPENDENCY
# ==========================================

def get_database(request: Request) -> DatabaseConnection:
    """Retrieve the application database manager."""

    database = getattr(
        request.app.state,
        "database",
        None
    )

    if database is None:

        raise HTTPException(
            status_code=503,
            detail="Database service unavailable."
        )

    return database


DatabaseDependency = Annotated[
    DatabaseConnection,
    Depends(get_database)
]


# ==========================================
# 2. DATABASE SESSION DEPENDENCY
# ==========================================

def get_db_session(
    database: DatabaseDependency
) -> Iterator[Session]:
    """Provide an independent database session."""

    with database.session_factory() as session:

        yield session


DatabaseSession = Annotated[
    Session,
    Depends(get_db_session)
]


# ==========================================
# 3. PRIVATE STORAGE DEPENDENCY
# ==========================================

def get_storage(request: Request) -> FileStorageService:
    """Retrieve the private document storage service."""

    storage = getattr(
        request.app.state,
        "storage",
        None
    )

    # Reject the request if storage has not
    # been initialized.

    if storage is None:

        raise HTTPException(
            status_code=503,
            detail="Document storage unavailable."
        )

    return storage


StorageDependency = Annotated[
    FileStorageService,
    Depends(get_storage)
]