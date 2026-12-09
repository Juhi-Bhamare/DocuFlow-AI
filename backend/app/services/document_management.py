"""Private PDF download, deletion and recovery of interrupted deletion."""
from sqlalchemy import select
from fastapi import HTTPException
from backend.app.db.model_registry import User, Document
from .file_storage import FileStorageError, MAX_FILE_SIZE_BYTES


def _owned_document(session, owner, document_id, lock=False):
    stmt = select(Document).where(Document.id == document_id, Document.user_id == owner)
    if lock:
        stmt = stmt.with_for_update()
    doc = session.execute(stmt).scalar_one_or_none()
    if doc is None:
        raise HTTPException(404, 'Document not found.')
    return doc


def _paths(storage, owner, document_id):
    try:
        path = storage.build_path(owner, document_id)
        marker = path.with_suffix('.pdf.deleting')
        if marker.is_symlink() or marker.resolve() != marker:
            raise FileStorageError('Unsafe deletion marker.')
        return path, marker
    except (FileStorageError, OSError, RuntimeError):
        raise HTTPException(503, 'Document storage unavailable.') from None


def _check_key(doc, storage):
    if doc.storage_key != storage.build_storage_key(doc.user_id, doc.id):
        raise HTTPException(409, 'Document storage metadata mismatch.')


def download_document(database, storage, services, token, document_id):
    # The user lock coordinates with account deletion and document persistence.
    with database.transaction() as session:
        user, _, _ = services.session_revocation._require_active_session(session, token)
        doc = _owned_document(session, user.id, document_id, lock=True)
        _check_key(doc, storage)
        path, marker = _paths(storage, user.id, doc.id)
        if marker.exists():
            raise HTTPException(503, 'Document requires storage reconciliation.')
        try:
            with path.open('rb') as source:
                data = source.read(MAX_FILE_SIZE_BYTES + 1)
        except OSError:
            raise HTTPException(503, 'Stored PDF unavailable.') from None
        if len(data) != doc.file_size_bytes or len(data) > MAX_FILE_SIZE_BYTES or not data.startswith(b'%PDF-'):
            raise HTTPException(409, 'Stored PDF integrity check failed.')
        return data, doc.original_filename


def delete_document(database, storage, services, token, document_id):
    # Rename before the database commit; never unlink the only copy before commit.
    # A persistent marker enables recovery even if the process crashes at commit.
    with database.transaction() as session:
        user, _, _ = services.session_revocation._require_active_session(session, token)
        doc = _owned_document(session, user.id, document_id, lock=True)
        _check_key(doc, storage)
        if doc.status == 'processing':
            raise HTTPException(409, 'Document is being processed.')
        path, marker = _paths(storage, user.id, doc.id)
        try:
            if path.exists() and marker.exists():
                raise HTTPException(409, 'Document requires storage reconciliation.')
            if path.exists():
                if not path.is_file():
                    raise HTTPException(503, 'Document storage unavailable.')
                path.rename(marker)
            elif marker.exists() and not marker.is_file():
                raise HTTPException(503, 'Document storage unavailable.')
        except OSError:
            raise HTTPException(503, 'Document storage unavailable.') from None
        # Existing document foreign keys cascade to all derived records.
        session.delete(doc)
        session.flush()
    # Commit confirmed. A crash or unlink failure leaves a recoverable marker.
    try:
        marker.unlink(missing_ok=True)
    except OSError:
        return {'deleted': True, 'cleanup_pending': True}
    return {'deleted': True, 'cleanup_pending': False}


def reconcile_marker(database, storage, owner, document_id, *, apply=False):
    """Offline only: inspect an exact marker against committed metadata."""
    path, marker = _paths(storage, owner, document_id)
    with database.transaction() as session:
        session.execute(select(User.id).where(User.id == owner).with_for_update()).scalar_one_or_none()
        doc = session.execute(select(Document).where(Document.id == document_id).with_for_update()).scalar_one_or_none()
        if not marker.is_file() or path.exists():
            return 'conflict_or_missing'
        if doc is not None:
            if doc.user_id != owner or doc.storage_key != storage.build_storage_key(owner, document_id):
                return 'conflict_or_missing'
            if apply:
                marker.rename(path)
            return 'restore'
        if apply:
            marker.unlink()
        return 'purge'
