# DOCUFLOW AI - LOCAL API SERVER LAUNCHER

import logging

from copy import deepcopy

import uvicorn
from uvicorn.config import LOGGING_CONFIG


# ==========================================
# 1. SAFE SERVER LOG FORMATTER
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
# 2. BUILD SERVER LOG CONFIGURATION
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
# 3. START LOCAL API SERVER
# ==========================================

def run_server() -> None:

    print("=" * 60)
    print("DOCUFLOW AI - LOCAL API SERVER")
    print("=" * 60)
    print("API:     http://127.0.0.1:8000")
    print("Swagger: http://127.0.0.1:8000/docs")
    print("Mode:    Local development")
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
# 4. ENTRY POINT
# ==========================================

if __name__ == "__main__":

    run_server()