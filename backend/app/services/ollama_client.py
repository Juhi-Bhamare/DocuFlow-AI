# ==========================================
# DOCUFLOW AI - REUSABLE OLLAMA CLIENT
# ==========================================

import json
import time
from typing import Any
from urllib import request, error


# ==========================================
# 1. DEFAULT CONFIGURATION
# ==========================================

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"

DEFAULT_MODEL = "qwen3:4b"

DEFAULT_TIMEOUT = 180

DEFAULT_CONTEXT_LENGTH = 4096


# ==========================================
# 2. CUSTOM EXCEPTION
# ==========================================

class OllamaClientError(Exception):
    """Raised when communication with Ollama fails."""

    pass


# ==========================================
# 3. OLLAMA CLIENT CLASS
# ==========================================

class OllamaClient:

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        timeout: int = DEFAULT_TIMEOUT
    ):

        self.model = model
        self.timeout = timeout

        # Avoid routing local requests through a proxy.
        self.opener = request.build_opener(
            request.ProxyHandler({})
        )


    # ==========================================
    # 4. STRUCTURED RESPONSE GENERATION
    # ==========================================

    def generate_structured(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        max_tokens: int = 1024
    ) -> dict[str, Any]:

        # Prepare the request payload.
        payload = {

            "model": self.model,

            "messages": messages,

            "format": schema,

            "stream": False,

            "think": False,

            "options": {
                "temperature": 0,
                "num_ctx": DEFAULT_CONTEXT_LENGTH,
                "num_predict": max_tokens
            }
        }

        start_time = time.perf_counter()

        try:

            # Convert the Python dictionary to JSON bytes.
            json_data = json.dumps(payload).encode("utf-8")

            # Create the HTTP request.
            api_request = request.Request(
                url=OLLAMA_URL,
                data=json_data,
                headers={
                    "Content-Type": "application/json"
                },
                method="POST"
            )

            # Send the request to Ollama.
            with self.opener.open(
                api_request,
                timeout=self.timeout
            ) as response:

                response_data = json.loads(
                    response.read().decode("utf-8")
                )

            # Reject incomplete model responses.
            if response_data.get("done_reason") != "stop":

                raise OllamaClientError(
                    "Model response was incomplete. "
                    f"Reason: {response_data.get('done_reason')}"
                )

            # Extract the generated message.
            raw_content = response_data["message"]["content"]

            # Convert generated JSON into a Python dictionary.
            parsed_content = json.loads(raw_content)

            if not isinstance(parsed_content, dict):

                raise OllamaClientError(
                    "Expected a JSON object from the model."
                )

            # Calculate total request duration.
            elapsed_time = time.perf_counter() - start_time

            # Retrieve token generation measurements.
            output_tokens = response_data.get("eval_count", 0)

            generation_duration = (
                response_data.get("eval_duration", 0) / 1e9
            )

            tokens_per_second = 0.0

            if generation_duration > 0:

                tokens_per_second = (
                    output_tokens / generation_duration
                )

            # Return extracted data and performance metadata.
            return {

                "data": parsed_content,

                "metadata": {
                    "model": self.model,

                    "processing_time_seconds": round(
                        elapsed_time, 3
                    ),

                    "input_tokens": response_data.get(
                        "prompt_eval_count", 0
                    ),

                    "output_tokens": output_tokens,

                    "tokens_per_second": round(
                        tokens_per_second, 2
                    ),

                    "completion_reason": response_data.get(
                        "done_reason"
                    )
                }
            }

        except error.HTTPError as exc:

            raise OllamaClientError(
                f"Ollama HTTP error: {exc.code}"
            ) from exc

        except error.URLError as exc:

            raise OllamaClientError(
                "Could not connect to Ollama. "
                "Make sure the local server is running."
            ) from exc

        except TimeoutError as exc:

            raise OllamaClientError(
                "Ollama request exceeded the timeout limit."
            ) from exc

        except (ValueError, KeyError, TypeError) as exc:

            raise OllamaClientError(
                "Ollama returned an invalid response."
            ) from exc


# ==========================================
# 5. STANDALONE CLIENT TEST
# ==========================================

if __name__ == "__main__":

    print("=" * 50)
    print("DOCUFLOW AI - REUSABLE CLIENT TEST")
    print("=" * 50)

    client = OllamaClient()

    test_schema = {

        "type": "object",

        "properties": {
            "status": {
                "type": "string",
                "enum": ["success"]
            },
            "message": {
                "type": "string"
            }
        },

        "required": ["status", "message"],

        "additionalProperties": False
    }

    test_messages = [

        {
            "role": "system",
            "content": "Return only the requested JSON object."
        },

        {
            "role": "user",
            "content": (
                "Set status to 'success' and message to "
                "'Reusable Ollama client is working.'"
            )
        }
    ]

    expected_data = {
        "status": "success",
        "message": "Reusable Ollama client is working."
    }

    try:

        result = client.generate_structured(
            messages=test_messages,
            schema=test_schema,
            max_tokens=128
        )

        print("\n===== CLIENT RESPONSE =====")

        print(json.dumps(result, indent=4))

        if result["data"] == expected_data:

            print("\nReusable Client Test: PASSED")

        else:

            print("\nReusable Client Test: FAILED")
            raise SystemExit(1)

    except OllamaClientError as exc:

        print("\nReusable Client Test: FAILED")
        print(f"Error: {exc}")
        raise SystemExit(1)
