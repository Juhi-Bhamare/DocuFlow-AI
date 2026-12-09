"""Single-document RAG, with repeated ownership and snapshot validation."""
from threading import BoundedSemaphore
from sqlalchemy import select
from fastapi import HTTPException
from backend.app.db.model_registry import DocumentChunk, UserPreferences
from .document_indexing import _owned, _READY, _valid
from .document_chunking import chunk_document, source_digest, ChunkingError
from .embedding_client import EmbeddingClient, EmbeddingError
from .rag_core import SourceChunk, rank_chunks, evidence, prompt, parse_answer, insufficient, GENERATION_MODEL, retrieval_question

_SLOT=BoundedSemaphore(1)


def _snapshot_locked(session, services, token, document_id):
    doc=_owned(session,services,token,document_id)
    if doc.status not in _READY or not doc.extracted_text:
        raise HTTPException(409,'Process and index the document first.')
    rows=session.scalars(select(DocumentChunk).where(DocumentChunk.document_id==document_id)
                        .order_by(DocumentChunk.chunk_index)).all()
    digest=source_digest(doc.extracted_text)
    if not _valid(rows,digest):
        raise HTTPException(409,'Document index is missing or stale. Reindex first.')
    try:
        expected=chunk_document(doc.extracted_text,doc.page_count)
    except ChunkingError:
        raise HTTPException(409,'Document text is not indexable.') from None
    if len(rows)!=len(expected) or any((r.chunk_index,r.page_number,r.content)!=
            (c.chunk_index,c.page_number,c.content) for r,c in zip(rows,expected,strict=True)):
        raise HTTPException(409,'Document index is incomplete. Reindex first.')
    lang=session.scalar(select(UserPreferences.answer_language).where(UserPreferences.user_id==doc.user_id)) or 'auto'
    return (digest, rows[0].model_digest, lang, tuple(
        SourceChunk(r.chunk_index,r.page_number,r.content,tuple(r.embedding)) for r in rows))

def _snapshot(database, services, token, document_id):
    with database.transaction() as session:
        return _snapshot_locked(session, services, token, document_id)


def run_rag(database,services,token,document_id,question,*,limit=6,generate=False,history=(),expected_snapshot=None):
    # Authorization comes before local model access. No arbitrary user-selected model or URL.
    original=_snapshot(database,services,token,document_id)
    if expected_snapshot is not None and original != expected_snapshot:
        raise HTTPException(409, 'Document index or preferences changed. Retry.')
    if not _SLOT.acquire(blocking=False):
        raise HTTPException(503,'Document question answering is busy. Retry shortly.')
    try:
        digest,model_digest,language,chunks=original
        client=EmbeddingClient()
        if client.model_digest()!=model_digest:
            raise HTTPException(409,'Embedding model changed. Reindex first.')
        query=client.embed([retrieval_question(question, history)],expected_digest=model_digest)[0]
        sources=evidence(rank_chunks(query,chunks,limit))
        # Recheck access before sending private evidence to the local generator.
        if _snapshot(database,services,token,document_id)!=original:
            raise HTTPException(409,'Document index or preferences changed. Retry.')
        if not generate:
            return {'document_id':document_id,'sources':sources}
        if sources:
            response=client._request('/api/chat',{'model':GENERATION_MODEL,'messages':prompt(question,sources,language,history=history),
                'stream':False,'think':False,'format':'json','keep_alive':0,
                'options':{'temperature':0,'num_ctx':8192,'num_predict':768}})
            result=parse_answer(response,sources,language)
        else:
            result=insufficient(language)
        if _snapshot(database,services,token,document_id)!=original:
            raise HTTPException(409,'Document index or preferences changed. Retry.')
        return {'document_id':document_id, **result}
    except EmbeddingError:
        raise HTTPException(503,'Local AI service unavailable or returned an invalid result. Retry.') from None
    finally:
        _SLOT.release()
