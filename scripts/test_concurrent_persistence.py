# DOCUFLOW AI - CONCURRENT PERSISTENCE TESTS

import time

from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select, delete, func, text

from backend.app.db.model_registry import (
    User,
    Document,
    DocumentFingerprintRecord,
    InvoiceRecord,
    ReceiptRecord,
    ProcessingHistoryRecord,
    DocumentReviewRecord,
    DuplicateMatchRecord
)

from backend.app.db.repositories.document_repository import (
    DocumentRepository
)

from backend.app.db.repositories.duplicate_match_repository import (
    DuplicateMatchRepository
)

from backend.app.db.repositories.processing_history_repository import (
    ProcessingHistoryRepository
)

from backend.app.db.repositories.document_review_repository import (
    DocumentReviewRepository
)

from backend.app.schemas.invoice import InvoiceData

from backend.app.services.database_connection import (
    DatabaseConnection
)

from backend.app.services.document_persistence import (
    DocumentPersistenceService,
    DocumentPersistenceError,
    PersistencePayload
)

from backend.app.services.duplicate_detector import (
    DocumentFingerprint,
    DuplicateMatchType
)


# ==========================================
# 1. TEST PAYLOAD GENERATION
# ==========================================

def build_payload(
    user_id,
    document_id,
    file_hash,
    text_hash,
    financial_hash,
    invoice_number
):

    invoice = InvoiceData(
        invoice_number=invoice_number,
        vendor_name="Synthetic Technologies",
        invoice_date=date(2026, 12, 5),
        currency="INR",
        subtotal=Decimal("10000"),
        tax=Decimal("1800"),
        total=Decimal("11800")
    )

    fingerprint = DocumentFingerprint(
        document_id=str(document_id),
        scope_id=str(user_id),
        file_hash=file_hash,
        text_hash=text_hash,
        financial_fingerprint=financial_hash
    )

    return PersistencePayload(
        fingerprint=fingerprint,
        route="invoice",
        document_type="invoice",
        page_count=1,
        extraction_method="digital_text",
        extracted_text=f"Synthetic invoice {invoice_number}",
        financial_data=invoice,
        requires_review=False,
        review_reasons=[],
        duration_ms=2000
    )


# ==========================================
# 2. TRANSACTION SAFETY TIMEOUTS
# ==========================================

def configure_timeouts(session):

    # These settings apply only to this transaction.

    session.execute(
        text("SET LOCAL lock_timeout = '10s'")
    )

    session.execute(
        text("SET LOCAL statement_timeout = '15s'")
    )


# ==========================================
# 3. CONCURRENT WORKER
# ==========================================

def second_worker(
    database,
    user_id,
    payload,
    pid_queue
):

    try:

        # Each worker must have its own database session.

        with database.transaction() as session:

            configure_timeouts(session)

            backend_pid = session.execute(
                text("SELECT pg_backend_pid()")
            ).scalar_one()

            # Inform the first worker which PostgreSQL
            # connection belongs to this worker.

            pid_queue.put(backend_pid)

            service = DocumentPersistenceService(
                session
            )

            result = service.persist(
                user_id,
                payload
            )

        return "committed", result

    except DocumentPersistenceError as exc:

        return "rejected", str(exc)


# ==========================================
# 4. RUN TWO COMPETING TRANSACTIONS
# ==========================================

def run_concurrent_pair(
    database,
    user_id,
    first_payload,
    second_payload
):

    pid_queue = Queue()

    with ThreadPoolExecutor(max_workers=1) as executor:

        # Worker A persists its result but deliberately
        # keeps the outer transaction uncommitted.

        with database.transaction() as session:

            configure_timeouts(session)

            first_pid = session.execute(
                text("SELECT pg_backend_pid()")
            ).scalar_one()

            service = DocumentPersistenceService(
                session
            )

            first_result = service.persist(
                user_id,
                first_payload
            )

            # Worker B uses a separate connection.

            future = executor.submit(
                second_worker,
                database,
                user_id,
                second_payload,
                pid_queue
            )

            second_pid = pid_queue.get(timeout=5)

            if first_pid == second_pid:

                raise AssertionError(
                    "Workers must use independent connections."
                )

            # Inspect actual PostgreSQL lock contention.

            blocked = False

            deadline = time.monotonic() + 5

            while time.monotonic() < deadline:

                blocking_pids = session.execute(
                    text("""
                        SELECT pg_blocking_pids(:pid)
                    """),
                    {"pid": second_pid}
                ).scalar_one()

                if first_pid in blocking_pids:

                    blocked = True
                    break

                if future.done():

                    break

                time.sleep(0.05)

            print("   Worker A PID:", first_pid)
            print("   Worker B PID:", second_pid)

            print(
                "   Lock contention observed:",
                blocked
            )

            if not blocked:

                raise AssertionError(
                    "Expected PostgreSQL lock contention "
                    "was not observed."
                )

        # Worker A has now committed.
        # Worker B can acquire the released account lock.

        second_outcome, second_result = future.result(
            timeout=20
        )

    return (
        first_result,
        second_outcome,
        second_result,
        blocked
    )


# ==========================================
# 5. LIVE CONCURRENCY TESTS
# ==========================================

def run_live_tests():

    print("=" * 65)
    print("DOCUFLOW AI - CONCURRENT PERSISTENCE TEST")
    print("=" * 65)

    started = time.perf_counter()

    database = DatabaseConnection()

    user_id = uuid4()

    document_ids = []
    checks = []

    cleanup_needed = False

    def check(name, condition):

        if not condition:

            print(f"{name}: FAILED")

            raise AssertionError(name)

        checks.append(name)

        print(f"{name}: PASSED")

    try:

        # Create committed synthetic test records so
        # both independent workers can access them.

        with database.transaction() as session:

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

            revision = session.execute(text("""
                SELECT version_num
                FROM docuflow.alembic_version
            """)).scalar_one()

            from scripts.regression_schema import expected_revision

            if revision != expected_revision():

                raise RuntimeError(
                    "Unexpected migration revision."
                )

            print("Database Identity: VERIFIED")

            cleanup_needed = True

            session.add(
                User(
                    id=user_id,
                    email=(
                        f"concurrency-{user_id.hex}"
                        "@example.com"
                    )
                )
            )

            session.flush()

            repository = DocumentRepository(session)

            original_id = repository.create_document(
                user_id,
                "concurrent_original.pdf",
                2048
            ).id

            duplicate_id = repository.create_document(
                user_id,
                "concurrent_duplicate.pdf",
                2048
            ).id

            same_document_id = repository.create_document(
                user_id,
                "same_document.pdf",
                2048
            ).id

            document_ids.extend([
                original_id,
                duplicate_id,
                same_document_id
            ])

        # ==================================
        # 6. TWO MATCHING DOCUMENTS
        # ==================================

        print("\n--- CONCURRENT DUPLICATE TEST ---")

        original_payload = build_payload(
            user_id,
            original_id,
            "a" * 64,
            "b" * 64,
            "c" * 64,
            "CONCURRENT-001"
        )

        duplicate_payload = build_payload(
            user_id,
            duplicate_id,
            "a" * 64,
            "b" * 64,
            "c" * 64,
            "CONCURRENT-001"
        )

        (
            original,
            outcome,
            duplicate,
            blocked
        ) = run_concurrent_pair(
            database,
            user_id,
            original_payload,
            duplicate_payload
        )

        check(
            "Concurrent account lock contention verified",
            blocked
        )

        check(
            "First transaction registers unique document",
            original.status == "processed"
            and not original.duplicate_detection
            .duplicate_detected
        )

        check(
            "Second transaction detects newly committed duplicate",
            outcome == "committed"
            and duplicate.status == "review_required"
            and duplicate.requires_review
            and duplicate.duplicate_detection
            .strongest_match == DuplicateMatchType.EXACT_FILE
        )

        # Verify the committed duplicate evidence.

        with database.session_factory() as session:

            matches = DuplicateMatchRepository(session)

            history = ProcessingHistoryRepository(session)

            duplicate_matches = matches.list_matches(
                user_id,
                duplicate_id
            )

            duplicate_history = history.list_history(
                user_id,
                duplicate_id
            )

            check(
                "Concurrent duplicate evidence committed",
                len(duplicate_matches) == 1
                and duplicate_matches[0].matched_document_id
                == original_id
                and duplicate_matches[0].matches_file
                and duplicate_matches[0].matches_text
                and duplicate_matches[0].matches_financial
                and len(duplicate_history) == 1
                and duplicate_history[0].details[
                    "duplicate_detected"
                ] is True
            )

        # ==================================
        # 7. SAME DOCUMENT PROCESSED TWICE
        # ==================================

        print("\n--- SAME DOCUMENT CONCURRENCY TEST ---")

        same_payload = build_payload(
            user_id,
            same_document_id,
            "d" * 64,
            "e" * 64,
            "f" * 64,
            "CONCURRENT-002"
        )

        (
            winner,
            loser_outcome,
            loser_result,
            same_blocked
        ) = run_concurrent_pair(
            database,
            user_id,
            same_payload,
            same_payload
        )

        check(
            "Same-document lock contention verified",
            same_blocked
        )

        check(
            "First worker processes document successfully",
            winner.status == "processed"
            and not winner.duplicate_detection
            .duplicate_detected
        )

        check(
            "Second worker cannot persist same document again",
            loser_outcome == "rejected"
            and loser_result
            == "Document is not awaiting processing."
        )

        # ==================================
        # 8. COMMITTED DATA VERIFICATION
        # ==================================

        print("\n--- COMMITTED DATA VERIFICATION ---")

        with database.session_factory() as session:

            history = ProcessingHistoryRepository(session)

            matches = DuplicateMatchRepository(session)

            reviews = DocumentReviewRepository(session)

            same_history = history.list_history(
                user_id,
                same_document_id
            )

            invoice_count = session.scalar(
                select(func.count())
                .select_from(InvoiceRecord)
                .where(
                    InvoiceRecord.document_id
                    == same_document_id
                )
            )

            fingerprint_count = session.scalar(
                select(func.count())
                .select_from(DocumentFingerprintRecord)
                .where(
                    DocumentFingerprintRecord.document_id
                    == same_document_id
                )
            )

            check(
                "No repeated financial or processing records",
                invoice_count == 1
                and fingerprint_count == 1
                and len(same_history) == 1
                and matches.list_matches(
                    user_id,
                    same_document_id
                ) == []
            )

            review_records = [
                reviews.get_review(
                    user_id,
                    document_id
                )
                for document_id in document_ids
            ]

            check(
                "All concurrent documents remain pending approval",
                all(
                    record is not None
                    and record.status == "pending"
                    and record.block_automatic_registration
                    for record in review_records
                )
            )

    finally:

        # ==================================
        # 9. CLEAN UP COMMITTED TEST DATA
        # ==================================

        try:

            if cleanup_needed:

                print("\n--- CLEANUP VERIFICATION ---")

                with database.transaction() as session:

                    session.execute(
                        delete(Document).where(
                            Document.user_id == user_id
                        )
                    )

                    session.execute(
                        delete(User).where(
                            User.id == user_id
                        )
                    )

                with database.session_factory() as session:

                    remaining_users = session.scalar(
                        select(func.count())
                        .select_from(User)
                        .where(User.id == user_id)
                    )

                    remaining_documents = session.scalar(
                        select(func.count())
                        .select_from(Document)
                        .where(
                            Document.user_id == user_id
                        )
                    )

                    remaining_related = 0

                    related_models = [
                        DocumentFingerprintRecord,
                        InvoiceRecord,
                        ReceiptRecord,
                        ProcessingHistoryRecord,
                        DocumentReviewRecord
                    ]

                    for model in related_models:

                        remaining_related += session.scalar(
                            select(func.count())
                            .select_from(model)
                            .where(
                                model.document_id.in_(
                                    document_ids
                                )
                            )
                        )

                    remaining_matches = session.scalar(
                        select(func.count())
                        .select_from(DuplicateMatchRecord)
                        .where(
                            DuplicateMatchRecord
                            .candidate_document_id
                            .in_(document_ids)

                            | DuplicateMatchRecord
                            .matched_document_id
                            .in_(document_ids)
                        )
                    )

                    remaining_related += remaining_matches

                print(
                    "Remaining users:",
                    remaining_users
                )

                print(
                    "Remaining documents:",
                    remaining_documents
                )

                print(
                    "Remaining related records:",
                    remaining_related
                )

                check(
                    "Complete committed test data cleanup",
                    remaining_users == 0
                    and remaining_documents == 0
                    and remaining_related == 0
                )

        finally:

            database.dispose()

            print("Database Engine Disposed: YES")

    # ======================================
    # 10. FINAL SUMMARY
    # ======================================

    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("FINAL CONCURRENT PERSISTENCE TEST SUMMARY")
    print("=" * 65)

    print(f"Checks Passed: {len(checks)}/10")
    print(f"Checks Failed: {10 - len(checks)}")
    print(f"Execution Time: {elapsed:.3f} seconds")

    if len(checks) != 10:

        raise SystemExit(1)

    print("Concurrent Persistence Verification: PASSED")
    print("ALL 10 CONCURRENCY CHECKS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    run_live_tests()
