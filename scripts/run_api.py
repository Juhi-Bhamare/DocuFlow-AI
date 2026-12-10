
# DOCUFLOW AI - LOCAL API SERVER LAUNCHER

import logging
import os
import shutil

from pathlib import Path
from copy import deepcopy

import uvicorn
from uvicorn.config import LOGGING_CONFIG


# ==========================================
# 1. AUTOMATIC TESSERACT DISCOVERY
# ==========================================

def configure_tesseract() -> bool:
    """Make Tesseract available to the local API process."""

    # Respect an existing working PATH configuration.
    if shutil.which("tesseract"):
        return True

    # Other operating systems normally use PATH.
    if os.name != "nt":
        return False

    # Discover standard Windows installation directories.
    installation_roots = [
        os.environ.get("ProgramFiles"),
        os.environ.get("ProgramW6432"),
        os.environ.get("ProgramFiles(x86)"),
    ]

    for root in installation_roots:

        if not root:
            continue

        directory = Path(root) / "Tesseract-OCR"
        executable = directory / "tesseract.exe"

        if executable.is_file():

            existing_path = os.environ.get("PATH", "")

            os.environ["PATH"] = os.pathsep.join(
                part
                for part in (
                    str(directory),
                    existing_path,
                )
                if part
            )

            return shutil.which("tesseract") is not None

    return False


# ==========================================
# 2. SAFE SERVER LOG FORMATTER
# ==========================================

class SafeServerFormatter(logging.Formatter):

    SAFE_EVENTS = {
        "Started server process [%d]": "Server started.",
        "Waiting for application startup.": "Starting application.",
        "Application startup complete.": "Application ready.",
        "Shutting down": "Server shutting down.",
        "Waiting for application shutdown.": "Stopping application.",
        "Application shutdown complete.": "Application stopped.",
        "Finished server process [%d]": "Server stopped."
    }

    def format(self, record: logging.LogRecord) -> str:

        # Only permit predefined lifecycle messages.
        # Never include raw exception details.

        message = "Server event recorded."

        if isinstance(record.msg, str):

            message = self.SAFE_EVENTS.get(
                record.msg,
                message
            )

        if record.levelno >= logging.ERROR:

            message = (
                "Server error occurred. "
                "Check DocuFlow application logs."
            )

        return f"{record.levelname}: {message}"


# ==========================================
# 3. BUILD SERVER LOG CONFIGURATION
# ==========================================

def build_log_config() -> dict:

    config = deepcopy(LOGGING_CONFIG)

    config["formatters"]["default"] = {
        "()": SafeServerFormatter
    }

    config["formatters"]["access"] = {
        "()": SafeServerFormatter
    }

    # Disable ordinary Uvicorn access logging.
    # DocuFlow already provides structured request logs.

    config["loggers"]["uvicorn.access"]["handlers"] = []

    config["loggers"]["uvicorn.access"]["propagate"] = False

    return config


# ==========================================
# 4. START LOCAL API SERVER
# ==========================================

def run_server() -> None:

    ocr_available = configure_tesseract()

    print("=" * 60)
    print("DOCUFLOW AI - LOCAL API SERVER")
    print("=" * 60)
    print("API:     http://127.0.0.1:8000")
    print("Swagger: http://127.0.0.1:8000/docs")
    print("Mode:    Local development")

    if ocr_available:
        print("OCR:     Tesseract detected")
    else:
        print("OCR:     Tesseract not detected")

    print("=" * 60, flush=True)

    uvicorn.run(
        "backend.app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
        access_log=False,
        log_level="info",
        log_config=build_log_config()
    )


# ==========================================
# 5. ENTRY POINT
# ==========================================

if __name__ == "__main__":

    run_server()
