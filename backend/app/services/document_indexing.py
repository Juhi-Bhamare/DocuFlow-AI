"""Authenticate twice, embed outside transactions, and atomically replace an index."""
from threading import BoundedSemaphore
from sqlalchemy import select, delete
from fastapi import HTTPException
from backend.app.db.model_registry import Document, DocumentChunk
from .document_chunking import chunk_document, source_digest, CHUNK_VERSION, ChunkingError
from .embedding_client import EmbeddingClient, EmbeddingError, MODEL_NAME

_INDEX_SLOT = BoundedSemaphore(1)
_READY = {"processed", "review_required", "unsupported"}


def _owned(session, services, token, document_id):
    user, _, _ = services.session_revocation._require_active_session(session, token)
    doc = session.execute(select(Document).where(Document.id == document_id, Document.user_id == user.id)
        .with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
    if doc is None:
        raise HTTPException(404, "Document not found.")
    return doc


def _metadata(session, document_id):
    return session.execute(select(DocumentChunk.chunk_index, DocumentChunk.page_number,
        DocumentChunk.source_digest, DocumentChunk.model_digest, DocumentChunk.chunk_version,
        DocumentChunk.embedding_model).where(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index)).all()


def _valid(rows, digest, model_digest=None):
    return bool(rows) and all(row.chunk_index == i and row.source_digest == digest
        and row.chunk_version == CHUNK_VERSION and row.embedding_model == MODEL_NAME
        and row.model_digest == rows[0].model_digest
        and (model_digest is None or row.model_digest == model_digest)
        for i,row in enumerate(rows))


def _result(document_id, state, rows=()):
    return {"document_id": document_id, "state": state, "chunk_count":len(rows),
        "embedding_model":MODEL_NAME if rows else None,
        "model_digest":rows[0].model_digest if rows else None,
        "indexed_pages": sorted({row.page_number for row in rows})}


def index_status(database, services, token, document_id):
    with database.transaction() as session:
        doc = _owned(session, services, token, document_id)
        if doc.status not in _READY or not doc.extracted_text:
            return _result(document_id, "text_unavailable")
        rows = _metadata(session, document_id)
        if _valid(rows, source_digest(doc.extracted_text)):
            return _result(document_id, "indexed", rows)
        return _result(document_id, "stale" if rows else "not_indexed")


def index_document(database, services, token, document_id):
    # First verify ownership before accessing the model or private text.
    with database.transaction() as session:
        doc = _owned(session, services, token, document_id)
        if doc.status not in _READY or not doc.extracted_text:
            raise HTTPException(409, "Process the document and obtain extracted text first.")
        text, page_count = doc.extracted_text, doc.page_count
        digest = source_digest(text)
    try:
        chunks = chunk_document(text, page_count)
    except ChunkingError:
        raise HTTPException(422, "Document text cannot be indexed safely.") from None
    if not _INDEX_SLOT.acquire(blocking=False):
        raise HTTPException(503, "Document indexing is busy. Retry shortly.")
    try:
        client = EmbeddingClient()
        model_digest = client.model_digest()
        with database.transaction() as session:
            doc = _owned(session, services, token, document_id)
            if doc.status not in _READY or doc.extracted_text != text or doc.page_count != page_count:
                raise HTTPException(409, "Document changed; retry indexing.")
            rows = _metadata(session, document_id)
            if len(rows) == len(chunks) and _valid(rows, digest, model_digest):
                return _result(document_id, "indexed", rows)
        # Network/model work is deliberately outside the database transaction.
        vectors = client.embed([chunk.content for chunk in chunks], expected_digest=model_digest)
        if len(vectors) != len(chunks):
            raise EmbeddingError("Unexpected embedding count.")
        with database.transaction() as session:
            doc = _owned(session, services, token, document_id)
            if doc.status not in _READY or doc.extracted_text != text or doc.page_count != page_count:
                raise HTTPException(409, "Document changed; retry indexing.")
            session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
            for chunk, vector in zip(chunks, vectors, strict=True):
                session.add(DocumentChunk(document_id=document_id, chunk_index=chunk.chunk_index,
                    page_number=chunk.page_number, content=chunk.content, source_digest=digest,
                    model_digest=model_digest, embedding_model=MODEL_NAME, chunk_version=CHUNK_VERSION,
                    embedding=vector))
            session.flush()
            return _result(document_id, "indexed", _metadata(session, document_id))
    except EmbeddingError:
        raise HTTPException(503, "Local embedding service unavailable. Retry indexing later.") from None
    finally:
        _INDEX_SLOT.release()
