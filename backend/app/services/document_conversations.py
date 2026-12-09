"""Private, document-scoped conversation CRUD and atomic RAG turns."""
from sqlalchemy import select, func, text
from fastapi import HTTPException
from backend.app.db.model_registry import DocumentConversation, ConversationTurn
from .document_indexing import _owned
from .document_rag import run_rag, _snapshot_locked

MAX_CHATS = 100
MAX_TURNS = 100


def _chat(session, document_id, conversation_id):
    row = session.execute(select(DocumentConversation).where(
        DocumentConversation.document_id == document_id,
        DocumentConversation.id == conversation_id).with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, 'Conversation not found.')
    return row


def _summary(row):
    return {key: getattr(row, key) for key in ('id', 'document_id', 'title', 'turn_count', 'created_at', 'updated_at')}


def _turn(row):
    return {key: getattr(row, key) for key in ('turn_number', 'question', 'answer', 'status', 'sources', 'created_at')}


def create_chat(database, services, token, docid, title):
    with database.transaction() as session:
        _owned(session, services, token, docid)
        count = session.scalar(select(func.count()).select_from(DocumentConversation).where(DocumentConversation.document_id == docid))
        if count >= MAX_CHATS:
            raise HTTPException(409, 'Document conversation limit reached.')
        row = DocumentConversation(document_id=docid, title=title)
        session.add(row); session.flush(); session.refresh(row)
        return _summary(row)


def list_chats(database, services, token, docid):
    with database.transaction() as session:
        _owned(session, services, token, docid)
        rows = session.scalars(select(DocumentConversation).where(DocumentConversation.document_id == docid).order_by(DocumentConversation.updated_at.desc(), DocumentConversation.id).limit(MAX_CHATS)).all()
        return [_summary(row) for row in rows]


def read_chat(database, services, token, docid, chatid, offset, limit):
    with database.transaction() as session:
        _owned(session, services, token, docid)
        row = _chat(session, docid, chatid)
        turns = session.scalars(select(ConversationTurn).where(ConversationTurn.conversation_id == chatid).order_by(ConversationTurn.turn_number).offset(offset).limit(limit)).all()
        return {**_summary(row), 'turns': [_turn(t) for t in turns], 'offset': offset}


def rename_chat(database, services, token, docid, chatid, title):
    with database.transaction() as session:
        _owned(session, services, token, docid)
        row = _chat(session, docid, chatid)
        if row.title != title:
            row.title = title
            row.updated_at = session.scalar(select(func.greatest(func.clock_timestamp(), row.updated_at)))
        session.flush()
        return _summary(row)


def delete_chat(database, services, token, docid, chatid):
    with database.transaction() as session:
        _owned(session, services, token, docid)
        row = _chat(session, docid, chatid)
        session.delete(row); session.flush()
    return {'deleted': True}


def prepare_chat(database, services, token, docid, chatid, expected_turn_count):
    with database.transaction() as session:
        _owned(session, services, token, docid)
        row = _chat(session, docid, chatid)
        if row.turn_count != expected_turn_count or row.turn_count >= MAX_TURNS:
            raise HTTPException(409, 'Conversation changed or turn limit reached. Reload the conversation.')
        prior = session.scalars(select(ConversationTurn).where(ConversationTurn.conversation_id == chatid).order_by(ConversationTurn.turn_number.desc()).limit(2)).all()
        history = tuple({'question': t.question[-600:], 'answer': t.answer[:900]} for t in reversed(prior))
        snapshot = _snapshot_locked(session, services, token, docid)
    return history, snapshot


def commit_chat(database, services, token, docid, chatid, question, expected_turn_count, snapshot, answer):
    with database.transaction() as session:
        _owned(session, services, token, docid)
        row = _chat(session, docid, chatid)
        if row.turn_count != expected_turn_count:
            raise HTTPException(409, 'Conversation changed. Reload the conversation.')
        if _snapshot_locked(session, services, token, docid) != snapshot:
            raise HTTPException(409, 'Document index or preferences changed. Retry.')
        turn = ConversationTurn(conversation_id=chatid, turn_number=expected_turn_count+1,
            question=question, answer=answer['answer'], status=answer['status'], sources=answer['sources'])
        session.add(turn)
        row.turn_count += 1
        row.updated_at = session.scalar(select(func.greatest(func.clock_timestamp(), row.updated_at)))
        session.flush(); session.refresh(turn)
        result = _turn(turn)
    return result


def ask_chat(database, services, token, docid, chatid, question, expected_turn_count, limit):
    history, snapshot = prepare_chat(database, services, token, docid, chatid, expected_turn_count)
    # No transaction or locks held while Ollama runs.
    answer = run_rag(database, services, token, docid, question, limit=limit, generate=True, history=history, expected_snapshot=snapshot)
    return commit_chat(database, services, token, docid, chatid, question, expected_turn_count, snapshot, answer)
