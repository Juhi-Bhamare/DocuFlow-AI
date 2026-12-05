# DOCUFLOW AI - PROCESSING HISTORY REPOSITORY

import re
from uuid import UUID, uuid4

from sqlalchemy import select, func, text
from sqlalchemy.orm import Session

from ..document_model import Document
from ..processing_history_model import ProcessingHistoryRecord
from ..user_model import User


class ProcessingHistoryRepositoryError(ValueError):
    """Raised when a processing history operation is invalid."""


# Only allow explicitly approved processing metadata.
# Never store raw document text, passwords or exception messages.

ALLOWED_METADATA = {
    "processing_skipped",
    "requires_review",
    "duplicate_detected"
}

VALID_OUTCOMES = {
    "completed",
    "skipped",
    "failed"
}

VALID_ROUTES = {
    "invoice",
    "receipt",
    "unsupported",
    "manual_review"
}


# ==========================================
# 1. PROCESSING HISTORY REPOSITORY
# ==========================================

class ProcessingHistoryRepository:

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def validate_ids(user_id, document_id):

        if not isinstance(user_id, UUID):
            raise ProcessingHistoryRepositoryError(
                "User ID must be a UUID."
            )

        if not isinstance(document_id, UUID):
            raise ProcessingHistoryRepositoryError(
                "Document ID must be a UUID."
            )

    # ======================================
    # 2. RECORD A PROCESSING ATTEMPT
    # ======================================

    def record_attempt(
        self,
        user_id: UUID,
        document_id: UUID,
        outcome: str,
        duration_ms: int,
        route: str | None = None,
        error_code: str | None = None,
        details: dict | None = None
    ) -> ProcessingHistoryRecord:

        self.validate_ids(user_id, document_id)

        if (
            not isinstance(outcome, str)
            or outcome not in VALID_OUTCOMES
        ):
            raise ProcessingHistoryRepositoryError(
                "Invalid processing outcome."
            )

        if route is not None and (
            not isinstance(route, str)
            or route not in VALID_ROUTES
        ):
            raise ProcessingHistoryRepositoryError(
                "Invalid processing route."
            )

        if outcome == "completed" and route is None:
            raise ProcessingHistoryRepositoryError(
                "Completed processing requires a route."
            )

        if (
            type(duration_ms) is not int
            or not 0 <= duration_ms <= 2**63 - 1
        ):
            raise ProcessingHistoryRepositoryError(
                "Invalid processing duration."
            )

        if outcome == "failed":

            if (
                not isinstance(error_code, str)
                or not re.fullmatch(
                    r"[A-Z][A-Z0-9_]{0,99}",
                    error_code
                )
            ):
                raise ProcessingHistoryRepositoryError(
                    "Failed processing requires a valid error code."
                )

        elif error_code is not None:

            raise ProcessingHistoryRepositoryError(
                "Only failed processing may contain an error code."
            )

        # Validate metadata against a strict allowlist.

        if details is None:
            details = {}

        if not isinstance(details, dict):
            raise ProcessingHistoryRepositoryError(
                "Processing details must be a dictionary."
            )

        for key, value in details.items():

            if key not in ALLOWED_METADATA:
                raise ProcessingHistoryRepositoryError(
                    "Unsupported processing metadata field."
                )

            if type(value) is not bool:
                raise ProcessingHistoryRepositoryError(
                    "Processing metadata values must be boolean."
                )

        # Verify document ownership before writing.

        owned_document = self.session.scalar(
            select(Document.id).where(
                Document.id == document_id,
                Document.user_id == user_id
            )
        )

        if owned_document is None:
            raise ProcessingHistoryRepositoryError(
                "Document not found in this account."
            )

        record = ProcessingHistoryRecord(
            id=uuid4(),
            document_id=document_id,
            outcome=outcome,
            route=route,
            duration_ms=duration_ms,
            error_code=error_code,
            details=dict(details)
        )

        self.session.add(record)

        # The caller controls the transaction.

        self.session.flush()

        return record

    # ======================================
    # 3. RETRIEVE PROCESSING HISTORY
    # ======================================

    def list_history(
        self,
        user_id: UUID,
        document_id: UUID,
        limit: int = 20,
        offset: int = 0
    ) -> list[ProcessingHistoryRecord]:

        self.validate_ids(user_id, document_id)

        if type(limit) is not int or not 1 <= limit <= 100:
            raise ProcessingHistoryRepositoryError(
                "Limit must be between 1 and 100."
            )

        if (
            type(offset) is not int
            or not 0 <= offset <= 2**63 - 1
        ):
            raise ProcessingHistoryRepositoryError(
                "Invalid pagination offset."
            )

        statement = (
            select(ProcessingHistoryRecord)
            .join(
                Document,
                Document.id
                == ProcessingHistoryRecord.document_id
            )
            .where(
                Document.user_id == user_id,
                ProcessingHistoryRecord.document_id
                == document_id
            )
            .order_by(
                ProcessingHistoryRecord.created_at.desc(),
                ProcessingHistoryRecord.id.desc()
            )
            .limit(limit)
            .offset(offset)
        )

        return list(
            self.session.scalars(statement).all()
        )


# ==========================================
# 4. LIVE DATABASE TESTS
# ==========================================

def run_live_tests():

    import time

    from .document_repository import DocumentRepository

    from ...services.database_connection import (
        DatabaseConnection
    )

    print("=" * 65)
    print("DOCUFLOW AI - PROCESSING HISTORY REPOSITORY TEST")
    print("=" * 65)

    started = time.perf_counter()
    database = DatabaseConnection()

    user_a = uuid4()
    user_b = uuid4()

    checks = []

    def check(name, condition):

        if not condition:
            print(f"{name}: FAILED")
            raise AssertionError(name)

        checks.append(name)
        print(f"{name}: PASSED")

    def rejected(operation):

        try:
            operation()

        except ProcessingHistoryRepositoryError:
            return True

        return False

    try:

        with database.session_factory() as session:

            try:

                identity = session.execute(text("""
                    SELECT
                        current_database(),
                        current_user,
                        current_schema()
                """)).one()

                if tuple(identity) != (
                    "docuflow_ai",
                    "docuflow_app",
                    "docuflow"
                ):
                    raise RuntimeError(
                        "Unexpected database identity."
                    )

                print("Database Identity: VERIFIED")

                session.add_all([
                    User(
                        id=user_a,
                        email=f"history-{user_a.hex}@example.com"
                    ),
                    User(
                        id=user_b,
                        email=f"history-{user_b.hex}@example.com"
                    )
                ])

                session.flush()

                documents = DocumentRepository(session)
                repository = ProcessingHistoryRepository(session)

                document = documents.create_document(
                    user_a,
                    "history_test.pdf",
                    2048
                )

                document_id = document.id

                print("\n--- PROCESSING ATTEMPTS ---")

                completed = repository.record_attempt(
                    user_id=user_a,
                    document_id=document_id,
                    outcome="completed",
                    route="invoice",
                    duration_ms=4800,
                    details={"requires_review": False}
                )

                skipped = repository.record_attempt(
                    user_id=user_a,
                    document_id=document_id,
                    outcome="skipped",
                    duration_ms=1,
                    details={
                        "processing_skipped": True,
                        "duplicate_detected": True
                    }
                )

                failed = repository.record_attempt(
                    user_id=user_a,
                    document_id=document_id,
                    outcome="failed",
                    duration_ms=1500,
                    error_code="OCR_EXTRACTION_FAILED"
                )

                expected_ids = {
                    completed.id,
                    skipped.id,
                    failed.id
                }

                session.expire_all()

                check(
                    "Completed attempt stored correctly",
                    completed.outcome == "completed"
                    and completed.route == "invoice"
                    and completed.duration_ms == 4800
                    and completed.created_at is not None
                    and completed.details == {
                        "requires_review": False
                    }
                )

                check(
                    "Skipped attempt stored correctly",
                    skipped.outcome == "skipped"
                    and skipped.route is None
                    and skipped.details["duplicate_detected"]
                    is True
                )

                check(
                    "Failed attempt stored correctly",
                    failed.outcome == "failed"
                    and failed.error_code
                    == "OCR_EXTRACTION_FAILED"
                    and failed.details == {}
                )

                print("\n--- HISTORY RETRIEVAL ---")

                history = repository.list_history(
                    user_a, document_id
                )

                check(
                    "All processing attempts retrieved",
                    {record.id for record in history}
                    == expected_ids
                    and len(history) == 3
                )

                paginated = []

                for offset in range(3):

                    page = repository.list_history(
                        user_a,
                        document_id,
                        limit=1,
                        offset=offset
                    )

                    paginated.extend(
                        record.id for record in page
                    )

                check(
                    "Deterministic history pagination",
                    paginated == [
                        record.id for record in history
                    ]
                    and repository.list_history(
                        user_a,
                        document_id,
                        offset=3
                    ) == []
                )

                print("\n--- ACCOUNT ISOLATION ---")

                check(
                    "Cross-account history retrieval blocked",
                    repository.list_history(
                        user_b, document_id
                    ) == []
                )

                check(
                    "Cross-account history writing blocked",
                    rejected(
                        lambda: repository.record_attempt(
                            user_b,
                            document_id,
                            "skipped",
                            1
                        )
                    )
                )

                check(
                    "Nonexistent document rejected",
                    rejected(
                        lambda: repository.record_attempt(
                            user_a,
                            uuid4(),
                            "skipped",
                            1
                        )
                    )
                )

                print("\n--- INPUT VALIDATION ---")

                invalid_states = [
                    {"outcome": "unknown"},
                    {
                        "outcome": "completed",
                        "route": None
                    },
                    {
                        "outcome": "failed",
                        "error_code": None
                    },
                    {
                        "outcome": "failed",
                        "error_code": "invalid error"
                    },
                    {
                        "outcome": "skipped",
                        "error_code": "INVALID_ERROR"
                    },
                    {"route": "invalid_route"}
                ]

                def attempt(**overrides):

                    arguments = {
                        "user_id": user_a,
                        "document_id": document_id,
                        "outcome": "skipped",
                        "duration_ms": 10
                    }

                    arguments.update(overrides)

                    return repository.record_attempt(
                        **arguments
                    )

                check(
                    "Invalid processing states rejected",
                    all(
                        rejected(
                            lambda: attempt(**values)
                        )
                        for values in invalid_states
                    )
                )

                check(
                    "Invalid duration and pagination rejected",
                    all([
                        rejected(
                            lambda: attempt(duration_ms=-1)
                        ),
                        rejected(
                            lambda: attempt(duration_ms=True)
                        ),
                        rejected(
                            lambda: repository.list_history(
                                user_a,
                                document_id,
                                limit=101
                            )
                        ),
                        rejected(
                            lambda: repository.list_history(
                                user_a,
                                document_id,
                                offset=-1
                            )
                        )
                    ])
                )

                check(
                    "Unsafe processing metadata rejected",
                    all([
                        rejected(
                            lambda: attempt(
                                details={
                                    "raw_document_text": "test"
                                }
                            )
                        ),
                        rejected(
                            lambda: attempt(
                                details={
                                    "requires_review": "yes"
                                }
                            )
                        ),
                        rejected(
                            lambda: attempt(details=["invalid"])
                        )
                    ])
                )

            finally:

                session.rollback()

                print("\nTest Transaction: ROLLED BACK")

        print("\n--- CLEANUP VERIFICATION ---")

        with database.session_factory() as session:

            remaining_users = session.scalar(
                select(func.count())
                .select_from(User)
                .where(User.id.in_([user_a, user_b]))
            )

            remaining_documents = session.scalar(
                select(func.count())
                .select_from(Document)
                .where(
                    Document.user_id.in_([user_a, user_b])
                )
            )

            remaining_history = session.scalar(
                select(func.count())
                .select_from(ProcessingHistoryRecord)
                .where(
                    ProcessingHistoryRecord.document_id
                    == document_id
                )
            )

            print("Remaining users:", remaining_users)
            print("Remaining documents:", remaining_documents)
            print("Remaining history records:", remaining_history)

            check(
                "Complete test transaction rollback",
                remaining_users == 0
                and remaining_documents == 0
                and remaining_history == 0
            )

    finally:

        database.dispose()
        print("Database Engine Disposed: YES")

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL PROCESSING HISTORY TEST SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {len(checks)}/12")
    print(f"Checks Failed: {12 - len(checks)}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if len(checks) != 12:
        raise SystemExit(1)

    print("Processing History Repository Verification: PASSED")
    print("=" * 65)


if __name__ == "__main__":
    run_live_tests()