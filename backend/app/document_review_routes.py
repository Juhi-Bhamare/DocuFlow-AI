
# DOCUFLOW AI - DOCUMENT REVIEW API ROUTES

from uuid import UUID

from fastapi import (
    APIRouter,
    HTTPException,
    Response,
    status,
)

from pydantic import BaseModel, ConfigDict

from .auth_dependencies import AuthenticatedUserID

from .services.api_dependencies import DatabaseSession
from .services.api_errors import APIErrorResponse

from .db.repositories.document_repository import (
    DocumentRepository,
)

from .db.repositories.document_review_repository import (
    DocumentReviewRepository,
)


# ==========================================
# 1. DOCUMENT REVIEW ROUTER
# ==========================================

router = APIRouter(
    prefix="/documents",
    tags=["Documents"],
)


# ==========================================
# 2. DOCUMENT REVIEW RESPONSE
# ==========================================

class DocumentReviewResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    document_id: UUID

    requires_review: bool

    review_record_available: bool

    review_status: str | None

    review_reasons: list[str]

    block_automatic_registration: bool | None


# ==========================================
# 3. RETRIEVE DOCUMENT REVIEW
# ==========================================

@router.get(
    "/{document_id}/review",
    response_model=DocumentReviewResponse,
    status_code=status.HTTP_200_OK,
    responses={
        401: {"model": APIErrorResponse},
        404: {"model": APIErrorResponse},
        422: {"model": APIErrorResponse},
        500: {"model": APIErrorResponse},
        503: {"model": APIErrorResponse},
    },
)
def get_document_review(
    document_id: UUID,
    account_id: AuthenticatedUserID,
    session: DatabaseSession,
    response: Response,
) -> DocumentReviewResponse:

    """Retrieve persisted review information for an owned document."""

    response.headers["Cache-Control"] = "no-store"

    # Verify document ownership.

    document_repository = DocumentRepository(session)

    document = document_repository.get_document(
        user_id=account_id,
        document_id=document_id,
    )

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found.",
        )

    # Retrieve the persisted review record.

    review_repository = DocumentReviewRepository(session)

    review = review_repository.get_review(
        user_id=account_id,
        document_id=document_id,
    )

    # A document may not have a review record yet.

    if review is None:
        return DocumentReviewResponse(
            document_id=document_id,
            requires_review=document.requires_review,
            review_record_available=False,
            review_status=None,
            review_reasons=[],
            block_automatic_registration=None,
        )

    # Return only the review information needed
    # by the authenticated document owner.

    return DocumentReviewResponse(
        document_id=document_id,
        requires_review=document.requires_review,
        review_record_available=True,
        review_status=review.status,
        review_reasons=list(review.review_reasons),
        block_automatic_registration=(
            review.block_automatic_registration
        ),
    )
