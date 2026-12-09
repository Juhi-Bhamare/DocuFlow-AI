"""Run the browser auth suite with real loopback delivery and synthetic fixtures."""

from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener
from uuid import uuid4
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time

from sqlalchemy import delete, select
import uvicorn

from backend.app.db.model_registry import Document, PendingRegistration, User
from backend.app.main import create_app
from backend.app.services import rate_limit_service
from backend.app.services.database_connection import DatabaseConnection
from backend.app.services.email_delivery_service import EmailDeliveryService
from backend.app.services.embedding_client import EmbeddingClient, EmbeddingError
from backend.app.services.file_storage import FileStorageService
from backend.app.services.password_service import PasswordService
from backend.app.services.sms_delivery_service import LocalSMSDeliveryService
from scripts.run_backend_regressions import clean_rate_limits, verify_ai, verify_delivery, verify_local_configuration
from scripts.test_document_rag_integration import make_pdf

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def ready(url):
    opener = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            with opener.open(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, URLError):
            time.sleep(0.15)
    raise RuntimeError("A local test server did not become ready.")


def cleanup_identity(email, phone):
    database = DatabaseConnection()
    try:
        with database.transaction() as session:
            session.execute(delete(PendingRegistration).where(
                PendingRegistration.email == email, PendingRegistration.phone_number == phone,
            ))
            owner = select(User.id).where(User.email == email, User.phone_number == phone)
            session.execute(delete(Document).where(Document.user_id.in_(owner)))
            session.execute(delete(User).where(User.email == email, User.phone_number == phone))
    finally:
        database.dispose()


def stop_process(process):
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def stop_api(server, thread):
    server.should_exit = True
    thread.join(10)
    if thread.is_alive():
        raise RuntimeError("The test API did not stop.")


def wait_for_free_ports():
    for port in (8000, 5173):
        with socket.socket() as listener:
            try:
                listener.bind(("127.0.0.1", port))
            except OSError:
                raise RuntimeError(f"Stop the application listening on port {port} first.") from None


def clean_seeded_user(user_id):
    database = DatabaseConnection()
    try:
        with database.transaction() as session:
            session.execute(delete(Document).where(Document.user_id == user_id))
            session.execute(delete(User).where(User.id == user_id))
    finally:
        database.dispose()


def seed_accounts(stack, labels):
    database = DatabaseConnection()
    accounts = []
    try:
        with database.transaction() as session:
            for label in labels:
                email = f"docuflow.browser.{uuid4().hex}@example.com"
                phone = f"+919{secrets.randbelow(10**9):09d}"
                password = f"Test-{uuid4()}"
                for model in (User, PendingRegistration):
                    if session.scalar(select(model.id).where(
                        (model.email == email) | (model.phone_number == phone),
                    ).limit(1)) is not None:
                        raise RuntimeError("Synthetic fixture is already in use.")
                now = datetime.now(timezone.utc)
                user_id = uuid4()
                session.add(User(id=user_id, full_name=label, email=email, phone_number=phone,
                                 email_verified_at=now, phone_verified_at=now, is_active=True,
                                 password_hash=PasswordService().hash_password(password)))
                accounts.append({"email": email, "phone": phone, "password": password})
                stack.callback(clean_seeded_user, user_id)
        return accounts
    finally:
        database.dispose()


def run(documents=False, match=None, settings=False):
    verify_local_configuration()
    verify_delivery()
    wait_for_free_ports()
    if documents:
        tesseract = Path(os.environ.get("ProgramFiles", "")) / "Tesseract-OCR" / "tesseract.exe"
        if not shutil.which("tesseract") and tesseract.is_file():
            os.environ["PATH"] = str(tesseract.parent) + os.pathsep + os.environ.get("PATH", "")
        verify_ai(os.environ)
    portable = FRONTEND / ".tooling" / "node-v24.24.0-win-x64" / "node.exe"
    node = shutil.which("node") or (str(portable) if portable.is_file() else None)
    if not node:
        raise RuntimeError("Node.js 24 is required to run the browser tests.")
    email = f"docuflow.browser.{uuid4().hex}@example.com"
    phone = f"+919{secrets.randbelow(10**9):09d}"
    database = DatabaseConnection()
    try:
        with database.session_factory() as session:
            for model in (User, PendingRegistration):
                if session.scalar(select(model.id).where(
                    (model.email == email) | (model.phone_number == phone),
                ).limit(1)) is not None:
                    raise RuntimeError("Synthetic identity is already in use. Rerun to generate a new one.")
    finally:
        database.dispose()

    tooling = FRONTEND / ".tooling"
    tooling.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=tooling, prefix="auth-browser-") as directory, ExitStack() as stack:
        inbox = Path(directory)
        (inbox / "identity.json").write_text(json.dumps({"email": email, "phone": phone}), encoding="utf-8")
        stack.callback(cleanup_identity, email, phone)
        browser_env = dict(os.environ, DOCUFLOW_AUTH_FIXTURE=str(inbox),
                           DOCUFLOW_BROWSER_CHANNEL=os.environ.get("DOCUFLOW_BROWSER_CHANNEL", "msedge"))
        replacement_email = None
        replacement_phone = None
        if settings:
            profile, contact, security = seed_accounts(stack, ("Settings Tester", "Contact Tester", "Security Tester"))
            replacement_email = f"docuflow.browser.{uuid4().hex}@example.com"
            replacement_phone = f"+919{secrets.randbelow(10**9):09d}"
            database = DatabaseConnection()
            try:
                with database.session_factory() as session:
                    for model in (User, PendingRegistration):
                        if session.scalar(select(model.id).where(
                            (model.email == replacement_email) | (model.phone_number == replacement_phone),
                        ).limit(1)) is not None:
                            raise RuntimeError("Replacement fixture is already in use.")
            finally:
                database.dispose()
            contact.update(newEmail=replacement_email, newPhone=replacement_phone)
            fixture = inbox / "settings-account.json"
            fixture.write_text(json.dumps({"profile": profile, "contact": contact, "security": security}), encoding="utf-8")
            browser_env["DOCUFLOW_SETTINGS_FIXTURE"] = str(fixture)
        if documents:
            fixture = inbox / "document-accounts.json"
            fixture.write_text(json.dumps(seed_accounts(stack, ("Library Owner", "Separate Reader"))), encoding="utf-8")
            browser_env["DOCUFLOW_DOCUMENT_FIXTURE"] = str(fixture)
            (inbox / "workspace.pdf").write_bytes(make_pdf([
                ["OCEAN ECOLOGY NOTES", "Blue whales are marine mammals.",
                 "Ocean currents influence marine ecosystems and habitat temperatures."],
                ["ORION COMMUNITY GARDEN PROJECT", "Project launch date: 17 September 2031.",
                 "The Orion community garden opens on 17 September 2031.",
                 "The garden committee coordinates tools and seed distribution."],
            ]))
            original_embed = EmbeddingClient.embed

            def test_embed(client, texts, *, expected_digest):
                # Test-only controls leave routing, authorization and streaming intact.
                mode = inbox / "workspace-provider"
                if mode.is_file():
                    selected = mode.read_text(encoding="ascii")
                    if selected == "fail":
                        raise EmbeddingError("Synthetic provider unavailable.")
                    if selected == "hold":
                        (inbox / "workspace-hold-reached").write_text("yes", encoding="ascii")
                        time.sleep(2)
                        (inbox / "workspace-hold-returned").write_text("yes", encoding="ascii")
                        raise EmbeddingError("Synthetic provider delay completed.")
                return original_embed(client, texts, expected_digest=expected_digest)

            stack.enter_context(patch.object(EmbeddingClient, "embed", test_embed))
        namespace = f"docuflow-browser-{uuid4().hex}"
        stack.enter_context(patch.object(rate_limit_service, "RATE_LIMIT_CONTEXT", namespace))
        buckets = set()
        original_hash = rate_limit_service.RateLimitService.hash_subject
        original_email = EmailDeliveryService.send_otp
        original_sms = LocalSMSDeliveryService.send_otp

        def track_hash(service, scope, subject):
            digest = original_hash(service, scope, subject)
            buckets.add((scope, digest))
            return digest

        def capture_email(delivery, recipient, code, purpose):
            original_email(delivery, recipient, code, purpose)
            if recipient == email and purpose in {"registration", "password_reset"}:
                (inbox / purpose).write_text(code, encoding="ascii")
            if recipient == replacement_email and purpose == "email_change":
                (inbox / purpose).write_text(code, encoding="ascii")

        def capture_sms(delivery, recipient, code, purpose):
            original_sms(delivery, recipient, code, purpose)
            if recipient == phone and purpose == "registration":
                (inbox / "sms").write_text(code, encoding="ascii")
            if recipient == replacement_phone and purpose == "phone_change":
                (inbox / purpose).write_text(code, encoding="ascii")

        stack.callback(clean_rate_limits, buckets)
        stack.enter_context(patch.object(rate_limit_service.RateLimitService, "hash_subject", track_hash))
        stack.enter_context(patch.object(EmailDeliveryService, "send_otp", capture_email))
        stack.enter_context(patch.object(LocalSMSDeliveryService, "send_otp", capture_sms))
        app = create_app(storage_factory=lambda: FileStorageService(inbox / "storage"))
        server = uvicorn.Server(uvicorn.Config(
            app, host="127.0.0.1", port=8000, proxy_headers=False,
            access_log=False, log_level="critical", timeout_graceful_shutdown=5,
        ))
        thread = Thread(target=server.run, daemon=True)
        thread.start()
        stack.callback(stop_api, server, thread)
        ready("http://127.0.0.1:8000/api/v1/health/ready")
        vite = subprocess.Popen(
            [node, "node_modules/vite/bin/vite.js"], cwd=FRONTEND,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        stack.callback(stop_process, vite)
        ready("http://127.0.0.1:5173/api/v1/health/ready")
        result = subprocess.run(
            [node, "node_modules/@playwright/test/cli.js", "test", "--workers=1",
             *(["--grep", match] if match else [])],
            cwd=FRONTEND, capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=browser_env,
            timeout=360 if documents else 180,
        )
        output = result.stdout + result.stderr
        for purpose in ("registration", "sms", "password_reset", "email_change", "phone_change"):
            path = inbox / purpose
            if path.exists():
                output = output.replace(path.read_text(encoding="ascii"), "[code]")
        print(re.sub(r"(?i)(?:test-|reset-)[0-9a-f-]{36}|\b[a-f0-9]{64}\b", "[credential]", output))
        return result.returncode


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", action="store_true", help="Include live document processing and indexing.")
    parser.add_argument("--settings", action="store_true", help="Include live account settings workflows.")
    parser.add_argument("--match", help="Run browser tests whose names match this expression.")
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = parser.parse_args()
    raise SystemExit(run(documents=args.documents, match=args.match, settings=args.settings))
