# DOCUFLOW AI - DOCUMENT API ROUTES

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    Request,
    Response,
    File,
    HTTPException,
    Query,
    UploadFile,
    status
)

from pydantic import BaseModel, ConfigDict, Field

from .services.api_dependencies import (
    DatabaseDependency,
    DatabaseSession,
    StorageDependency
)

from urllib.parse import quote
from .auth_dependencies import AuthenticatedUserID, AuthServicesDependency, BearerToken
from .services.auth_browser_security import validate_browser_request
from .services.document_management import download_document as read_private_pdf, delete_document as remove_private_pdf

from .services.document_upload import (
    DocumentUploadService,
    DocumentUploadError
)

from .services.document_processing_workflow import (
    DocumentProcessingWorkflow,
    DocumentProcessingWorkflowError
)

from .services.upload_limits import MAX_PDF_SIZE_BYTES
from .services.api_errors import APIErrorResponse

from .db.document_model import Document

from .db.repositories.document_repository import (
    DocumentRepository
)

from .db.repositories.financial_repository import (
    FinancialRepository
)

from .db.repositories.processing_history_repository import (
    ProcessingHistoryRepository
)

from .schemas.invoice import InvoiceData
from .schemas.receipt import ReceiptData


# ==========================================
# 1. DOCUMENT ROUTER
# ==========================================

def private_response(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/documents",
    tags=["Documents"],
    dependencies=[Depends(private_response)]
)


# ==========================================
# 2. UPLOAD RESPONSE MODEL
# ==========================================

class DocumentUploadResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    original_filename: str
    file_size_bytes: int

    status: Literal["uploaded"] = "uploaded"

    message: str = "Document uploaded successfully."


# ==========================================
# 3. PROCESSING RESPONSE MODEL
# ==========================================

class DocumentProcessingResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    document_id: UUID

    status: Literal[
        "processed",
        "review_required",
        "unsupported"
    ]

    processing_skipped: bool
    duplicate_detected: bool

    duplicate_match_type: Literal[
        "exact_file",
        "normalized_text",
        "financial_identity",
        "no_match"
    ]

    matched_document_ids: list[UUID]

    requires_review: bool
    block_automatic_registration: bool
    review_reasons: list[str]


# ==========================================
# 4. DOCUMENT METADATA RESPONSE
# ==========================================

class DocumentMetadataResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    original_filename: str
    mime_type: str
    file_size_bytes: int
    page_count: int | None

    document_type: Literal[
        "unknown",
        "invoice",
        "receipt",
        "other"
    ]

    status: Literal[
        "uploaded",
        "processing",
        "processed",
        "review_required",
        "unsupported",
        "failed"
    ]

    extraction_method: Literal[
        "digital_text",
        "ocr",
        "hybrid"
    ] | None

    requires_review: bool

    created_at: datetime
    updated_at: datetime


# ==========================================
# 5. DOCUMENT LIST RESPONSE
# ==========================================

class DocumentListResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    items: list[DocumentMetadataResponse]

    limit: int
    offset: int
    returned_count: int


# ==========================================
# 6. FINANCIAL RESPONSE MODELS
# ==========================================

class InvoiceFinancialResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    document_type: Literal["invoice"] = "invoice"
    financial_data: InvoiceData


class ReceiptFinancialResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    document_type: Literal["receipt"] = "receipt"
    financial_data: ReceiptData


DocumentFinancialResponse = Annotated[
    InvoiceFinancialResponse | ReceiptFinancialResponse,
    Field(discriminator="document_type")
]


# ==========================================
# 7. PROCESSING HISTORY RESPONSE MODELS
# ==========================================

class ProcessingAttemptResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    attempt_id: UUID

    outcome: Literal[
        "completed",
        "skipped",
        "failed"
    ]

    route: Literal[
        "invoice",
        "receipt",
        "unsupported",
        "manual_review"
    ] | None

    duration_ms: int = Field(ge=0)

    error_code: str | None

    details: dict[str, bool]

    created_at: datetime


class DocumentHistoryResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    document_id: UUID

    items: list[ProcessingAttemptResponse]

    limit: int
    offset: int
    returned_count: int


# Only these processing metadata fields
# are permitted in public history responses.

ALLOWED_HISTORY_DETAILS = {
    "processing_skipped",
    "requires_review",
    "duplicate_detected"
}


def sanitize_history_details(
    details: dict | None
) -> dict[str, bool]:

    if not isinstance(details, dict):
        return {}

    return {
        key: value
        for key, value in details.items()
        if key in ALLOWED_HISTORY_DETAILS
        and type(value) is bool
    }


# ==========================================
# 8. METADATA RESPONSE CONVERSION
# ==========================================

def build_document_metadata(
    document: Document
) -> DocumentMetadataResponse:

    return DocumentMetadataResponse(
        document_id=document.id,
        original_filename=document.original_filename,
        mime_type=document.mime_type,
        file_size_bytes=document.file_size_bytes,
        page_count=document.page_count,
        document_type=document.document_type,
        status=document.status,
        extraction_method=document.extraction_method,
        requires_review=document.requires_review,
        created_at=document.created_at,
        updated_at=document.updated_at
    )


# ==========================================
# 9. UPLOADED FILE VALIDATION
# ==========================================

def validate_uploaded_pdf(file: UploadFile) -> str:

    filename = file.filename

    if (
        not filename
        or filename != filename.strip()
        or len(filename) > 255
        or "/" in filename
        or "\\" in filename
        or any(
            ord(character) < 32
            or ord(character) == 127
            for character in filename
        )
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid document filename."
        )

    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=415,
            detail="Only PDF documents are supported."
        )

    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=415,
            detail="Unsupported document media type."
        )

    if type(file.size) is not int or file.size <= 0:
        raise HTTPException(
            status_code=400,
            detail="The uploaded document is empty or invalid."
        )

    if file.size > MAX_PDF_SIZE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="The PDF exceeds the permitted file size."
        )

    file.file.seek(0)
    signature = file.file.read(5)
    file.file.seek(0)

    if signature != b"%PDF-":
        raise HTTPException(
            status_code=415,
            detail="Invalid PDF file signature."
        )

    return filename


# ==========================================
# 10. PDF UPLOAD ENDPOINT
# ==========================================

@router.post(
    "/upload",
    status_code=status.HTTP_201_CREATED,
    response_model=DocumentUploadResponse,
    responses={
        400: {"model": APIErrorResponse},
        401: {"model": APIErrorResponse},
        413: {"model": APIErrorResponse},
        415: {"model": APIErrorResponse},
        422: {"model": APIErrorResponse},
        500: {"model": APIErrorResponse},
        503: {"model": APIErrorResponse}
    }
)
def upload_document(
    account_id: AuthenticatedUserID,
    database: DatabaseDependency,
    storage: StorageDependency,
    file: Annotated[
        UploadFile,
        File(description="PDF document, maximum 10 MiB")
    ]
) -> DocumentUploadResponse:

    """Upload and register a private PDF document."""

    filename = validate_uploaded_pdf(file)

    upload_service = DocumentUploadService(
        database,
        storage
    )

    try:
        registered = upload_service.register_upload(
            user_id=account_id,
            original_filename=filename,
            expected_size=file.size,
            source=file.file
        )

    except DocumentUploadError:
        raise HTTPException(
            status_code=500,
            detail="Document registration failed."
        ) from None

    return DocumentUploadResponse(
        document_id=registered.document_id,
        original_filename=filename,
        file_size_bytes=registered.file_size_bytes,
        status="uploaded"
    )


# ==========================================
# 11. PROCESSING ERROR MAPPING
# ==========================================

PROCESSING_ERROR_STATUS = {
    "INVALID_DOCUMENT_IDENTIFIERS": 400,
    "DOCUMENT_NOT_FOUND": 404,
    "DOCUMENT_NOT_AWAITING_PROCESSING": 409,
    "STORED_DOCUMENT_UNAVAILABLE": 503,
    "FILE_HASH_FAILED": 500,
    "DOCUMENT_INTEGRITY_CHECK_FAILED": 409,
    "DOCUMENT_PROCESSING_FAILED": 500,
    "DOCUMENT_PERSISTENCE_REJECTED": 500,
    "FAILURE_HISTORY_UNCONFIRMED": 500
}


# ==========================================
# 12. AI PROCESSING ENDPOINT
# ==========================================

@router.post(
    "/{document_id}/process",
    response_model=DocumentProcessingResponse,
    status_code=status.HTTP_200_OK,
    responses={
        400: {"model": APIErrorResponse},
        401: {"model": APIErrorResponse},
        404: {"model": APIErrorResponse},
        409: {"model": APIErrorResponse},
        422: {"model": APIErrorResponse},
        500: {"model": APIErrorResponse},
        503: {"model": APIErrorResponse}
    }
)
def process_document(
    document_id: UUID,
    account_id: AuthenticatedUserID,
    database: DatabaseDependency,
    storage: StorageDependency,
    language: Literal[
        "eng",
        "eng+hin+mar"
    ] = "eng"
) -> DocumentProcessingResponse:

    """Process an uploaded document using local AI."""

    workflow = DocumentProcessingWorkflow(
        database,
        storage
    )

    try:
        result = workflow.process(
            user_id=account_id,
            document_id=document_id,
            language=language
        )

    except DocumentProcessingWorkflowError as exc:

        http_status = PROCESSING_ERROR_STATUS.get(
            exc.error_code,
            500
        )

        raise HTTPException(
            status_code=http_status,
            detail="Document processing could not be completed."
        ) from None

    detection = result.duplicate_detection

    return DocumentProcessingResponse(
        document_id=result.document_id,
        status=result.status,
        processing_skipped=result.processing_skipped,
        duplicate_detected=detection.duplicate_detected,
        duplicate_match_type=detection.strongest_match.value,
        matched_document_ids=[
            UUID(str(match.matched_document_id))
            for match in detection.matches
        ],
        requires_review=result.requires_review,
        block_automatic_registration=(
            result.block_automatic_registration
        ),
        review_reasons=result.review_reasons
    )


# ==========================================
# 13. DOCUMENT LISTING ENDPOINT
# ==========================================

@router.get(
    "",
    response_model=DocumentListResponse,
    status_code=status.HTTP_200_OK,
    responses={
        401: {"model": APIErrorResponse},
        422: {"model": APIErrorResponse},
        500: {"model": APIErrorResponse},
        503: {"model": APIErrorResponse}
    }
)
def list_documents(
    account_id: AuthenticatedUserID,
    session: DatabaseSession,
    limit: Annotated[
        int,
        Query(
            ge=1,
            le=100,
            description="Maximum documents to return."
        )
    ] = 20,
    offset: Annotated[
        int,
        Query(
            ge=0,
            le=2147483647,
            description="Number of documents to skip."
        )
    ] = 0
) -> DocumentListResponse:

    """List documents belonging to the authenticated account."""

    repository = DocumentRepository(session)

    documents = repository.list_documents(
        user_id=account_id,
        limit=limit,
        offset=offset
    )

    items = [
        build_document_metadata(document)
        for document in documents
    ]

    return DocumentListResponse(
        items=items,
        limit=limit,
        offset=offset,
        returned_count=len(items)
    )


# ==========================================
# 14. DOCUMENT RETRIEVAL ENDPOINT
# ==========================================

@router.get(
    "/{document_id}",
    response_model=DocumentMetadataResponse,
    status_code=status.HTTP_200_OK,
    responses={
        401: {"model": APIErrorResponse},
        404: {"model": APIErrorResponse},
        422: {"model": APIErrorResponse},
        500: {"model": APIErrorResponse},
        503: {"model": APIErrorResponse}
    }
)
def get_document(
    document_id: UUID,
    account_id: AuthenticatedUserID,
    session: DatabaseSession
) -> DocumentMetadataResponse:

    """Retrieve metadata for an owned document."""

    repository = DocumentRepository(session)

    document = repository.get_document(
        user_id=account_id,
        document_id=document_id
    )

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found."
        )

    return build_document_metadata(document)


# ==========================================
# 15. FINANCIAL RETRIEVAL ENDPOINT
# ==========================================

@router.get(
    "/{document_id}/financial",
    response_model=DocumentFinancialResponse,
    status_code=status.HTTP_200_OK,
    responses={
        401: {"model": APIErrorResponse},
        404: {"model": APIErrorResponse},
        422: {"model": APIErrorResponse},
        500: {"model": APIErrorResponse},
        503: {"model": APIErrorResponse}
    }
)
def get_document_financial_data(
    document_id: UUID,
    account_id: AuthenticatedUserID,
    session: DatabaseSession
) -> DocumentFinancialResponse:

    """Retrieve extracted financial data for an owned document."""

    document_repository = DocumentRepository(session)

    document = document_repository.get_document(
        user_id=account_id,
        document_id=document_id
    )

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found."
        )

    financial_repository = FinancialRepository(session)

    financial_data = financial_repository.get_financial_record(
        user_id=account_id,
        document_id=document_id
    )

    if financial_data is None:
        raise HTTPException(
            status_code=404,
            detail="Financial data not available."
        )

    if (
        document.document_type == "invoice"
        and isinstance(financial_data, InvoiceData)
    ):
        return InvoiceFinancialResponse(
            document_id=document_id,
            document_type="invoice",
            financial_data=financial_data
        )

    if (
        document.document_type == "receipt"
        and isinstance(financial_data, ReceiptData)
    ):
        return ReceiptFinancialResponse(
            document_id=document_id,
            document_type="receipt",
            financial_data=financial_data
        )

    raise HTTPException(
        status_code=500,
        detail="Inconsistent financial record."
    )


# ==========================================
# 16. PROCESSING HISTORY ENDPOINT
# ==========================================

@router.get(
    "/{document_id}/history",
    response_model=DocumentHistoryResponse,
    status_code=status.HTTP_200_OK,
    responses={
        401: {"model": APIErrorResponse},
        404: {"model": APIErrorResponse},
        422: {"model": APIErrorResponse},
        500: {"model": APIErrorResponse},
        503: {"model": APIErrorResponse}
    }
)
def get_document_history(
    document_id: UUID,
    account_id: AuthenticatedUserID,
    session: DatabaseSession,
    limit: Annotated[
        int,
        Query(
            ge=1,
            le=100,
            description="Maximum processing attempts."
        )
    ] = 20,
    offset: Annotated[
        int,
        Query(
            ge=0,
            le=2147483647,
            description="Number of processing attempts to skip."
        )
    ] = 0
) -> DocumentHistoryResponse:

    """Retrieve processing history for an owned document."""

    # Verify ownership before accessing history.

    document_repository = DocumentRepository(session)

    document = document_repository.get_document(
        user_id=account_id,
        document_id=document_id
    )

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found."
        )

    # Retrieve paginated processing attempts.

    history_repository = ProcessingHistoryRepository(session)

    records = history_repository.list_history(
        user_id=account_id,
        document_id=document_id,
        limit=limit,
        offset=offset
    )

    # Return only permitted history fields.

    items = [
        ProcessingAttemptResponse(
            attempt_id=record.id,
            outcome=record.outcome,
            route=record.route,
            duration_ms=record.duration_ms,
            error_code=record.error_code,
            details=sanitize_history_details(
                record.details
            ),
            created_at=record.created_at
        )
        for record in records
    ]

    return DocumentHistoryResponse(
        document_id=document_id,
        items=items,
        limit=limit,
        offset=offset,
        returned_count=len(items)
    )


class DocumentDeletionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deleted: bool
    cleanup_pending: bool


@router.get("/{document_id}/download", response_class=Response,
            responses={200: {"content": {"application/pdf": {}}}})
def download_pdf(document_id: UUID, access_token: BearerToken,
                 services: AuthServicesDependency, database: DatabaseDependency,
                 storage: StorageDependency):
    data, filename = read_private_pdf(database, storage, services, access_token, document_id)
    disposition = "attachment; filename=\"document.pdf\"; filename*=UTF-8''" + quote(filename, safe="")
    return Response(content=data, media_type="application/pdf", headers={
        "Cache-Control": "no-store", "Content-Disposition": disposition,
        "X-Content-Type-Options": "nosniff"})


@router.delete("/{document_id}", response_model=DocumentDeletionResponse)
def delete_pdf(document_id: UUID, request: Request, access_token: BearerToken,
               services: AuthServicesDependency, database: DatabaseDependency,
               storage: StorageDependency):
    validate_browser_request(request, require_origin=True)
    return remove_private_pdf(database, storage, services, access_token, document_id)


# The index is deliberately independent of financial extraction/classification.
from .services.document_indexing import index_status, index_document


class DocumentIndexResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: UUID
    state: Literal["indexed", "not_indexed", "stale", "text_unavailable"]
    chunk_count: int
    embedding_model: str | None
    model_digest: str | None
    indexed_pages: list[int]


@router.get("/{document_id}/index", response_model=DocumentIndexResponse)
def get_document_index(document_id: UUID, access_token: BearerToken,
                       services: AuthServicesDependency, database: DatabaseDependency):
    return index_status(database, services, access_token, document_id)


@router.post("/{document_id}/index", response_model=DocumentIndexResponse)
def create_document_index(document_id: UUID, request: Request, access_token: BearerToken,
                          services: AuthServicesDependency, database: DatabaseDependency):
    validate_browser_request(request, require_origin=True)
    return index_document(database, services, access_token, document_id)


# Single-document semantic search and grounded local question answering.
from .services.document_rag import run_rag
from pydantic import StringConstraints


class DocumentQuestionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    question: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=2000)]
    limit: Annotated[int, Field(strict=True, ge=1, le=6)] = 6


class RetrievedSource(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_id: str
    chunk_index: int
    page_number: int
    excerpt: str
    similarity: float


class DocumentSearchResponse(BaseModel):
    document_id: UUID
    sources: list[RetrievedSource]


class DocumentAnswerResponse(DocumentSearchResponse):
    status: Literal['answered', 'insufficient']
    answer: str


@router.post('/{document_id}/search', response_model=DocumentSearchResponse)
def search_document(document_id: UUID, payload: DocumentQuestionRequest, request: Request,
                    access_token: BearerToken, services: AuthServicesDependency, database: DatabaseDependency):
    validate_browser_request(request, require_origin=True)
    return run_rag(database, services, access_token, document_id, payload.question, limit=payload.limit)


@router.post('/{document_id}/ask', response_model=DocumentAnswerResponse)
def ask_document(document_id: UUID, payload: DocumentQuestionRequest, request: Request,
                 access_token: BearerToken, services: AuthServicesDependency, database: DatabaseDependency):
    validate_browser_request(request, require_origin=True)
    return run_rag(database, services, access_token, document_id, payload.question, limit=payload.limit, generate=True)


# Document-scoped conversation history; owner is inherited from the document.
from .services import document_conversations as chats


class ConversationTitle(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    title: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=120)]


class ConversationQuestion(DocumentQuestionRequest):
    expected_turn_count: Annotated[int, Field(strict=True, ge=0, le=99)]


class ConversationSummary(BaseModel):
    id: UUID
    document_id: UUID
    title: str
    turn_count: int
    created_at: datetime
    updated_at: datetime


class ConversationTurnResponse(BaseModel):
    turn_number: int
    question: str
    answer: str
    status: Literal['answered', 'insufficient']
    sources: list[RetrievedSource]
    created_at: datetime


class ConversationDetail(ConversationSummary):
    turns: list[ConversationTurnResponse]
    offset: int


@router.post('/{document_id}/conversations', response_model=ConversationSummary, status_code=201)
def create_conversation(document_id: UUID, payload: ConversationTitle, request: Request, access_token: BearerToken,
                        services: AuthServicesDependency, database: DatabaseDependency):
    validate_browser_request(request, require_origin=True)
    return chats.create_chat(database, services, access_token, document_id, payload.title)


@router.get('/{document_id}/conversations', response_model=list[ConversationSummary])
def list_conversations(document_id: UUID, access_token: BearerToken, services: AuthServicesDependency, database: DatabaseDependency):
    return chats.list_chats(database, services, access_token, document_id)


@router.get('/{document_id}/conversations/{conversation_id}', response_model=ConversationDetail)
def get_conversation(document_id: UUID, conversation_id: UUID, access_token: BearerToken, services: AuthServicesDependency,
                     database: DatabaseDependency, offset: Annotated[int, Query(ge=0, le=100)] = 0,
                     limit: Annotated[int, Query(ge=1, le=50)] = 50):
    return chats.read_chat(database, services, access_token, document_id, conversation_id, offset, limit)


@router.patch('/{document_id}/conversations/{conversation_id}', response_model=ConversationSummary)
def rename_conversation(document_id: UUID, conversation_id: UUID, payload: ConversationTitle, request: Request,
                        access_token: BearerToken, services: AuthServicesDependency, database: DatabaseDependency):
    validate_browser_request(request, require_origin=True)
    return chats.rename_chat(database, services, access_token, document_id, conversation_id, payload.title)


@router.delete('/{document_id}/conversations/{conversation_id}')
def delete_conversation(document_id: UUID, conversation_id: UUID, request: Request, access_token: BearerToken,
                        services: AuthServicesDependency, database: DatabaseDependency):
    validate_browser_request(request, require_origin=True)
    return chats.delete_chat(database, services, access_token, document_id, conversation_id)


@router.post('/{document_id}/conversations/{conversation_id}/turns', response_model=ConversationTurnResponse, status_code=201)
def ask_conversation(document_id: UUID, conversation_id: UUID, payload: ConversationQuestion, request: Request,
                     access_token: BearerToken, services: AuthServicesDependency, database: DatabaseDependency):
    validate_browser_request(request, require_origin=True)
    return chats.ask_chat(database, services, access_token, document_id, conversation_id, payload.question, payload.expected_turn_count, payload.limit)


# SSE transport: preflight errors remain ordinary HTTP responses; errors after
# streaming begins are explicit error events, never successful saved turns.
from fastapi.responses import StreamingResponse
from .services.chat_streaming import stream_events, sse_body


@router.post('/{document_id}/conversations/{conversation_id}/turns/stream',
             response_class=StreamingResponse,
             responses={200: {'content': {'text/event-stream': {}}}})
def stream_conversation(document_id: UUID, conversation_id: UUID, payload: ConversationQuestion,
                        request: Request, access_token: BearerToken, services: AuthServicesDependency,
                        database: DatabaseDependency):
    validate_browser_request(request, require_origin=True)
    prepared = chats.prepare_chat(database, services, access_token, document_id, conversation_id, payload.expected_turn_count)
    events = stream_events(database, services, access_token, document_id, conversation_id,
                           payload.question, payload.expected_turn_count, payload.limit, prepared)
    return StreamingResponse(sse_body(events), media_type='text/event-stream',
        headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no', 'X-Content-Type-Options': 'nosniff'})
