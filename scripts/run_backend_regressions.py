"""Run the backend's existing standalone and unittest suites in isolation."""

import argparse
from contextlib import ExitStack
import getpass
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import smtplib
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, build_opener
from unittest.mock import patch
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
OFFLINE_SCRIPTS = {
    "test_application_lifecycle", "test_chat_streaming", "test_contact_change_batch",
    "test_conversation_context", "test_document_indexing", "test_document_rag",
}
LIVE_AI = {
    "test_chat_streaming_integration", "test_concurrent_persistence",
    "test_document_conversations_integration", "test_document_indexing_integration",
    "test_document_rag_integration", "test_document_routing", "test_duplicate_detection",
    "test_end_to_end_api", "test_end_to_end_persistence",
}


def modules():
    for path in sorted((ROOT / "backend" / "app").rglob("*.py")):
        source = path.read_text(encoding="utf-8-sig")
        if re.search(r"unittest\.main\(|unittest\.TextTestRunner\(", source):
            yield "offline", ".".join(path.relative_to(ROOT).with_suffix("").parts)
    for path in sorted((ROOT / "scripts").glob("test_*.py")):
        phase = "integration"
        if path.stem in OFFLINE_SCRIPTS:
            phase = "offline"
        elif path.stem in LIVE_AI:
            phase = "ai"
        yield phase, f"scripts.{path.stem}"


def verify_local_configuration():
    from backend.app.services.api_config import load_api_settings
    from backend.app.services.database_config import load_database_settings
    from backend.app.services.email_delivery_config import load_email_delivery_settings
    from backend.app.services.sms_delivery_config import load_sms_delivery_settings

    database = load_database_settings()
    email = load_email_delivery_settings()
    sms = load_sms_delivery_settings()
    if (
        load_api_settings().app_env not in {"development", "test"}
        or database.db_host not in LOOPBACK
        or (database.db_name, database.db_user, database.db_schema)
        != ("docuflow_ai", "docuflow_app", "docuflow")
        or email.host not in LOOPBACK or email.mode != "local_plaintext"
        or sms.mode != "local_simulated"
    ):
        raise RuntimeError("Live regressions require the local development database and delivery settings.")


def verify_delivery():
    from backend.app.services.email_delivery_config import load_email_delivery_settings

    email = load_email_delivery_settings()
    with smtplib.SMTP(email.host, email.port, timeout=5) as smtp:
        if smtp.ehlo()[0] != 250:
            raise RuntimeError("Local SMTP EHLO failed.")
    with build_opener(ProxyHandler({})).open("http://127.0.0.1:8025/", timeout=5) as response:
        if response.status != 200:
            raise RuntimeError("Mailpit web access failed.")


def verify_ai(env):
    opener = build_opener(ProxyHandler({}))
    with opener.open("http://127.0.0.1:11434/api/tags", timeout=5) as response:
        installed = {model["name"] for model in json.load(response)["models"]}
    if not {"qwen3:4b", "bge-m3:latest"}.issubset(installed):
        raise RuntimeError("Ollama is missing qwen3:4b or bge-m3.")
    tesseract = shutil.which("tesseract", path=env.get("PATH"))
    if not tesseract:
        raise RuntimeError("Tesseract was not found.")
    languages = subprocess.run(
        [tesseract, "--list-langs"], cwd=ROOT, env=env, capture_output=True,
        text=True, timeout=10, check=True,
    ).stdout.splitlines()
    if "eng" not in languages:
        raise RuntimeError("English OCR data is missing.")
    print("PASS Ollama models and English OCR", flush=True)
    if not {"hin", "mar"}.issubset(languages):
        print("Multilingual OCR benchmarks require optional hin and mar data.", flush=True)


def clean_rate_limits(buckets):
    if not buckets:
        return
    from sqlalchemy import delete, text, tuple_
    from backend.app.db.auth_rate_limit_model import AuthRateLimit
    from backend.app.services.database_connection import DatabaseConnection

    database = DatabaseConnection()
    try:
        with database.transaction() as session:
            session.execute(text("SET LOCAL lock_timeout = '5s'"))
            session.execute(delete(AuthRateLimit).where(
                tuple_(AuthRateLimit.scope, AuthRateLimit.subject_hash).in_(sorted(buckets))
            ))
    finally:
        database.dispose()


def run_suite(module, live):
    with ExitStack() as stack:
        if live:
            verify_local_configuration()
            from backend.app.services import rate_limit_service
            from backend.app.services.email_delivery_service import EmailDeliveryService

            stack.enter_context(patch.object(
                rate_limit_service, "RATE_LIMIT_CONTEXT", f"docuflow-regression-{uuid4().hex}",
            ))
            buckets = set()
            original_hash = rate_limit_service.RateLimitService.hash_subject

            def track_bucket(service, scope, subject):
                digest = original_hash(service, scope, subject)
                if rate_limit_service.RATE_LIMIT_CONTEXT.startswith(
                    ("docuflow-regression-", "docuflow-integration-")
                ):
                    buckets.add((scope, digest))
                return digest

            stack.callback(clean_rate_limits, buckets)
            stack.enter_context(patch.object(
                rate_limit_service.RateLimitService, "hash_subject", track_bucket,
            ))
            sent = {}
            original = EmailDeliveryService.send_otp

            def capture(delivery, recipient, code, purpose):
                original(delivery, recipient, code, purpose)
                if (
                    delivery._settings.host in LOOPBACK
                    and delivery._settings.mode == "local_plaintext"
                    and recipient.endswith("@example.com")
                ):
                    sent[purpose] = code

            def consume(purpose):
                try:
                    return sent.pop(purpose)
                except KeyError:
                    raise RuntimeError("No synthetic OTP was delivered for this test.") from None

            stack.enter_context(patch.object(EmailDeliveryService, "send_otp", capture))
            stack.enter_context(patch("builtins.input", lambda prompt: consume("registration")))
            stack.enter_context(patch.object(getpass, "getpass", lambda prompt: consume("password_reset")))

        with patch.object(sys, "argv", [module]):
            runpy.run_module(module, run_name="__main__", alter_sys=True)


def execute(args, env):
    with TemporaryDirectory(prefix=".regression-", dir=ROOT) as directory:
        return subprocess.run(
            [sys.executable, "-B", "-u", *args], cwd=ROOT,
            env=dict(env, TMP=directory, TEMP=directory, TMPDIR=directory),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("offline", "integration", "ai"))
    parser.add_argument("--match", help="Run only modules containing this string")
    parser.add_argument("--worker", nargs=2, metavar=("MODULE", "PHASE"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        module, phase = args.worker
        run_suite(module, phase != "offline")
        return 0

    selected = [
        (phase, module) for phase, module in modules()
        if (not args.phase or phase == args.phase) and (not args.match or args.match in module)
    ]
    selected.sort(key=lambda suite: ("offline", "integration", "ai").index(suite[0]))
    if not selected:
        parser.error("No matching suites.")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    if not shutil.which("tesseract"):
        tesseract = Path(os.environ.get("ProgramFiles", "")) / "Tesseract-OCR" / "tesseract.exe"
        if tesseract.is_file():
            env["PATH"] = f"{tesseract.parent}{os.pathsep}{env.get('PATH', '')}"

    gates = [("virtual environment dependencies", ["-m", "pip", "check"])]
    phases = {phase for phase, _ in selected}
    try:
        if phases - {"offline"}:
            verify_local_configuration()
            verify_delivery()
            print("PASS local configuration, Mailpit and simulated SMS mode", flush=True)
        if "ai" in phases:
            verify_ai(env)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"FAIL local prerequisites ({type(exc).__name__}). Check local service setup.", flush=True)
        return 1
    if phases - {"offline"}:
        gates += [
            ("migration head", ["-m", "alembic", "current", "--check-heads"]),
            ("schema drift", ["-m", "alembic", "check"]),
        ]
    for name, command in gates:
        result = execute(command, env)
        print(f"{'FAIL' if result.returncode else 'PASS'} {name}", flush=True)
        if result.returncode:
            return 1

    passed = failed = cases = skips = failures = errors = 0
    for phase, module in selected:
        command = ["-m", "scripts.run_backend_regressions", "--worker", module, phase]
        result = execute(command, env)
        runs = re.findall(r"^Ran (\d+) tests? in ", result.stdout, re.MULTILINE)
        cases += sum(map(int, runs))
        stats = dict(re.findall(r"(failures|errors|skipped)=(\d+)", result.stdout))
        skips += int(stats.get("skipped", 0))
        failures += int(stats.get("failures", 0))
        errors += int(stats.get("errors", 0))
        if result.returncode:
            failed += 1
        else:
            passed += 1
        suffix = f" ({'+'.join(runs)} unittest cases)" if runs else ""
        print(f"{'FAIL' if result.returncode else 'PASS'} {module}{suffix}", flush=True)
        if result.returncode:
            # Avoid echoing SMTP content, test identities, response bodies or configuration.
            for detail in re.findall(r"^(?:FAIL|ERROR): [\w. ()]+$|^Ran \d+ tests? in \S+$",
                                     result.stdout, re.MULTILINE):
                print(f"  {detail}", flush=True)
    print(f"Modules: {passed} passed, {failed} failed. Unittest: {cases} run, "
          f"{failures} failures, {errors} errors, {skips} skipped.", flush=True)
    return bool(failed)


if __name__ == "__main__":
    raise SystemExit(main())
