# DOCUFLOW AI - END-TO-END API REGRESSION TEST

import secrets

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import UUID, uuid4

from sqlalchemy import delete, select

from fastapi.testclient import TestClient

from backend.app.main import create_app

from backend.app.services.database_connection import DatabaseConnection
from backend.app.services.file_storage import FileStorageService
from backend.app.services.password_service import PasswordService

from backend.app.db.user_model import User
from backend.app.db.document_model import Document


BASE_URL = "/api/v1/documents"
ORIGIN = "http://127.0.0.1:8000"

PROJECT_ROOT = Path(__file__).resolve().parents[1]

FIXTURE_DIRECTORY = (
    PROJECT_ROOT / "tests" / "fixtures" / "invoices"
)


# ==========================================
# 1. TEST RESULT TRACKING
# ==========================================

class TestResults:

    def __init__(self):

        self.passed = 0

    def check(self, condition, message):

        if not condition:

            raise AssertionError(message)

        self.passed += 1

        print(f"[PASS {self.passed:02d}] {message}")


# ==========================================
# 2. TEST APPLICATION SETTINGS
# ==========================================

def login_headers(client, email, password):
    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": ORIGIN},
        json={"email": email, "password": password, "remember_me": False},
    )
    if response.status_code != 200:
        raise AssertionError(f"Synthetic account login returned HTTP {response.status_code}")
    return {"Authorization": "Bearer " + response.json()["access_token"], "Origin": ORIGIN}


# ==========================================
# 3. PDF UPLOAD HELPER
# ==========================================

def upload_pdf(client, headers, filename, content):

    response = client.post(
        f"{BASE_URL}/upload",
        headers=headers,
        files={
            "file": (
                filename,
                content,
                "application/pdf"
            )
        }
    )

    if response.status_code != 201:

        raise AssertionError(
            f"Upload returned HTTP {response.status_code}"
        )

    return UUID(response.json()["document_id"])


# ==========================================
# 4. MAIN REGRESSION TEST
# ==========================================

def run_tests():

    print("=" * 65)
    print("DOCUFLOW AI - END-TO-END API REGRESSION TEST")
    print("=" * 65)

    results = TestResults()

    overall_start = perf_counter()

    account_a = uuid4()
    account_b = uuid4()

    email_a = f"api-test-{account_a.hex}@example.com"
    email_b = f"api-test-{account_b.hex}@example.com"
    password = "Regression-Secure!" + secrets.token_hex(16)
    password_hash = PasswordService().hash_password(password)
    verified_at = datetime.now(timezone.utc)

    balanced_pdf = (
        FIXTURE_DIRECTORY / "balanced_invoice.pdf"
    ).read_bytes()

    mismatch_pdf = (
        FIXTURE_DIRECTORY / "mismatch_invoice.pdf"
    ).read_bytes()

    database = DatabaseConnection()

    try:

        # Create two isolated accounts.

        with database.transaction() as session:

            for account, email in ((account_a, email_a), (account_b, email_b)):
                session.add(User(
                    id=account,
                    email=email,
                    full_name="Synthetic API Regression User",
                    phone_number=f"+919{secrets.randbelow(10**9):09d}",
                    password_hash=password_hash,
                    email_verified_at=verified_at,
                    phone_verified_at=verified_at,
                    is_active=True,
                ))

        with TemporaryDirectory() as directory:

            storage = FileStorageService(
                storage_root=Path(directory) / "storage"
            )

            app_a = create_app(
                storage_factory=lambda: storage
            )

            app_b = create_app(
                storage_factory=lambda: storage
            )

            with TestClient(app_a, base_url=ORIGIN, client=("127.0.0.1", 10001)) as client_a:
                headers_a = login_headers(client_a, email_a, password)

                # ==========================
                # APPLICATION HEALTH
                # ==========================

                live = client_a.get(
                    "/api/v1/health/live"
                )

                ready = client_a.get(
                    "/api/v1/health/ready"
                )

                results.check(
                    live.status_code == 200
                    and ready.status_code == 200,
                    "Application and PostgreSQL health"
                )

                # ==========================
                # AUTHENTICATION
                # ==========================

                response = client_a.get(BASE_URL)

                results.check(
                    response.status_code == 401,
                    "Unauthenticated access rejected"
                )

                # ==========================
                # REGISTER TEST DOCUMENTS
                # ==========================

                original_id = upload_pdf(
                    client_a,
                    headers_a,
                    "original_invoice.pdf",
                    balanced_pdf
                )

                duplicate_id = upload_pdf(
                    client_a,
                    headers_a,
                    "duplicate_invoice.pdf",
                    balanced_pdf
                )

                mismatch_id = upload_pdf(
                    client_a,
                    headers_a,
                    "mismatch_invoice.pdf",
                    mismatch_pdf
                )

                results.check(
                    len({
                        original_id,
                        duplicate_id,
                        mismatch_id
                    }) == 3,
                    "Three independent document registrations"
                )

                # Verify physical file contents.

                results.check(
                    storage.get_pdf_path(
                        account_a,
                        original_id
                    ).read_bytes() == balanced_pdf,
                    "Private storage integrity"
                )

                # ==========================
                # CROSS-ACCOUNT SECURITY
                # ==========================

                with TestClient(app_b, base_url=ORIGIN, client=("127.0.0.1", 10002)) as client_b:
                    headers_b = login_headers(client_b, email_b, password)

                    response = client_b.get(
                        BASE_URL,
                        headers=headers_b
                    )

                    results.check(
                        response.status_code == 200
                        and response.json()["items"] == [],
                        "Cross-account listing isolation"
                    )

                    for suffix in (
                        "",
                        "/financial",
                        "/history"
                    ):

                        response = client_b.get(
                            f"{BASE_URL}/{original_id}{suffix}",
                            headers=headers_b
                        )

                        if response.status_code != 404:

                            raise AssertionError(
                                "Foreign document access was not rejected."
                            )

                    results.check(
                        True,
                        "Cross-account retrieval protection"
                    )

                    response = client_b.post(
                        f"{BASE_URL}/{original_id}/process",
                        headers=headers_b
                    )

                    results.check(
                        response.status_code == 404,
                        "Cross-account processing protection"
                    )

                # ==========================
                # ORIGINAL AI PROCESSING
                # ==========================

                start = perf_counter()

                response = client_a.post(
                    f"{BASE_URL}/{original_id}/process",
                    headers=headers_a
                )

                original_duration = (
                    perf_counter() - start
                )

                results.check(
                    response.status_code == 200,
                    "Real local AI processing"
                )

                original = response.json()

                results.check(
                    original["status"] == "processed"
                    and original["duplicate_detected"] is False
                    and original["processing_skipped"] is False,
                    "Original invoice processing outcome"
                )

                results.check(
                    original["block_automatic_registration"]
                    is True,
                    "Human approval requirement preserved"
                )

                # ==========================
                # FINANCIAL EXTRACTION
                # ==========================

                response = client_a.get(
                    f"{BASE_URL}/{original_id}/financial",
                    headers=headers_a
                )

                results.check(
                    response.status_code == 200,
                    "Financial data retrieval"
                )

                financial = response.json()["financial_data"]

                results.check(
                    financial["invoice_number"] == "INV-PDF-001"
                    and financial["vendor_name"] == "ABC Technologies"
                    and financial["invoice_date"] == "2026-12-05"
                    and financial["currency"] == "INR"
                    and Decimal(financial["subtotal"]) == Decimal("10000")
                    and Decimal(financial["tax"]) == Decimal("1800")
                    and Decimal(financial["total"]) == Decimal("11800"),
                    "All seven expected invoice fields"
                )

                # ==========================
                # EXACT DUPLICATE PROCESSING
                # ==========================

                start = perf_counter()

                response = client_a.post(
                    f"{BASE_URL}/{duplicate_id}/process",
                    headers=headers_a
                )

                duplicate_duration = (
                    perf_counter() - start
                )

                results.check(
                    response.status_code == 200,
                    "Duplicate processing request"
                )

                duplicate = response.json()

                results.check(
                    duplicate["duplicate_detected"] is True
                    and duplicate["processing_skipped"] is True
                    and duplicate["duplicate_match_type"] == "exact_file"
                    and duplicate["requires_review"] is True
                    and duplicate["block_automatic_registration"] is True
                    and str(original_id) in duplicate["matched_document_ids"],
                    "Exact duplicate detection and review protection"
                )

                response = client_a.get(
                    f"{BASE_URL}/{duplicate_id}/financial",
                    headers=headers_a
                )

                results.check(
                    response.status_code == 404,
                    "Skipped duplicate has no separate financial record"
                )

                # ==========================
                # FINANCIAL MISMATCH
                # ==========================

                response = client_a.post(
                    f"{BASE_URL}/{mismatch_id}/process",
                    headers=headers_a
                )

                results.check(
                    response.status_code == 200,
                    "Financial mismatch invoice processing"
                )

                mismatch = response.json()

                results.check(
                    mismatch["status"] == "review_required"
                    and mismatch["requires_review"] is True
                    and mismatch["block_automatic_registration"] is True,
                    "Financial mismatch requires human review"
                )

                response = client_a.get(
                    f"{BASE_URL}/{mismatch_id}/financial",
                    headers=headers_a
                )

                results.check(
                    response.status_code == 200,
                    "Mismatch financial record retrieval"
                )

                amounts = response.json()["financial_data"]

                results.check(
                    Decimal(amounts["subtotal"]) == Decimal("10000")
                    and Decimal(amounts["tax"]) == Decimal("1800")
                    and Decimal(amounts["total"]) == Decimal("12000"),
                    "Reported mismatch amounts preserved without correction"
                )

                # ==========================
                # PROCESSING HISTORY
                # ==========================

                response = client_a.get(
                    f"{BASE_URL}/{original_id}/history",
                    headers=headers_a
                )

                results.check(
                    response.status_code == 200
                    and response.json()["returned_count"] == 1
                    and response.json()["items"][0]["outcome"] == "completed",
                    "Original processing history"
                )

                response = client_a.get(
                    f"{BASE_URL}/{duplicate_id}/history",
                    headers=headers_a
                )

                results.check(
                    response.status_code == 200
                    and response.json()["returned_count"] == 1
                    and response.json()["items"][0]["outcome"] == "skipped",
                    "Duplicate processing history"
                )

                # ==========================
                # DOCUMENT RETRIEVAL
                # ==========================

                response = client_a.get(
                    f"{BASE_URL}/{original_id}",
                    headers=headers_a
                )

                results.check(
                    response.status_code == 200
                    and response.json()["document_type"] == "invoice"
                    and response.json()["page_count"] == 1
                    and response.json()["status"] == "processed",
                    "Processed document metadata retrieval"
                )

                response = client_a.get(
                    BASE_URL,
                    headers=headers_a
                )

                results.check(
                    response.status_code == 200
                    and {
                        item["document_id"]
                        for item in response.json()["items"]
                    } == {
                        str(original_id),
                        str(duplicate_id),
                        str(mismatch_id)
                    },
                    "Complete account document listing"
                )

                # ==========================
                # REPEATED PROCESSING
                # ==========================

                response = client_a.post(
                    f"{BASE_URL}/{original_id}/process",
                    headers=headers_a
                )

                results.check(
                    response.status_code == 409,
                    "Repeated processing prevented"
                )

                # ==========================
                # OPENAPI CONTRACT
                # ==========================

                schema = client_a.get(
                    "/openapi.json"
                ).json()

                expected_routes = [
                    ("post", f"{BASE_URL}/upload"),
                    ("post", f"{BASE_URL}/{{document_id}}/process"),
                    ("get", BASE_URL),
                    ("get", f"{BASE_URL}/{{document_id}}"),
                    ("get", f"{BASE_URL}/{{document_id}}/financial"),
                    ("get", f"{BASE_URL}/{{document_id}}/history")
                ]

                results.check(
                    all(
                        path in schema["paths"]
                        and method in schema["paths"][path]
                        and {"AuthenticationBearer": []}
                        in schema["paths"][path][method]["security"]
                        for method, path in expected_routes
                    ),
                    "All six authenticated API routes documented"
                )

                results.check(
                    app_a.state.database.engine.pool.checkedout() == 0,
                    "Database connection cleanup"
                )

            print("-" * 65)

            print(
                "Original processing:",
                round(original_duration, 3),
                "seconds"
            )

            print(
                "Duplicate processing:",
                round(duplicate_duration, 3),
                "seconds"
            )

            if duplicate_duration > 0:

                print(
                    "Duplicate processing speedup:",
                    round(
                        original_duration / duplicate_duration,
                        2
                    ),
                    "x"
                )

    finally:

        # Delete only the two isolated test accounts
        # and their associated document records.

        try:

            with database.transaction() as session:

                session.execute(
                    delete(Document).where(
                        Document.user_id.in_([
                            account_a,
                            account_b
                        ])
                    )
                )

                session.execute(
                    delete(User).where(
                        User.id.in_([
                            account_a,
                            account_b
                        ])
                    )
                )

            with database.session_factory() as session:

                remaining = session.execute(
                    select(Document.id).where(
                        Document.user_id.in_([
                            account_a,
                            account_b
                        ])
                    )
                ).all()

                results.check(
                    not remaining
                    and session.get(User, account_a) is None
                    and session.get(User, account_b) is None,
                    "Isolated database test data cleanup"
                )

        finally:

            database.dispose()

    overall_duration = (
        perf_counter() - overall_start
    )

    print("=" * 65)
    print("Checks Passed:", results.passed)
    print("Checks Failed: 0")

    print(
        "Total test duration:",
        round(overall_duration, 3),
        "seconds"
    )

    print("End-to-End API Regression: PASSED")
    print("=" * 65)


# ==========================================
# 5. ENTRY POINT
# ==========================================

if __name__ == "__main__":

    run_tests()
