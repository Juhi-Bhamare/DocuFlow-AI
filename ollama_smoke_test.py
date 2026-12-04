# ==========================================
# DOCUFLOW AI - LOCAL AI CONNECTION TEST
# ==========================================

import json
import time
from urllib import request, error


# ==========================================
# 1. OLLAMA CONFIGURATION
# ==========================================

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
MODEL_NAME = "qwen3:4b"


# ==========================================
# 2. DEFINE THE EXPECTED RESPONSE STRUCTURE
# ==========================================

response_schema = {
    "type": "object",
    "properties": {
        "status": {
            "type": "string"
        },
        "message": {
            "type": "string"
        }
    },
    "required": ["status", "message"],
    "additionalProperties": False
}


# ==========================================
# 3. PREPARE THE AI REQUEST
# ==========================================

payload = {
    "model": MODEL_NAME,

    "messages": [
        {
            "role": "system",
            "content": (
                "You are a connection testing assistant. "
                "Return only the requested JSON object."
            )
        },
        {
            "role": "user",
            "content": (
                "Set status to 'success' and message to "
                "'DocuFlow AI is connected to Ollama.'"
            )
        }
    ],

    "format": response_schema,
    "stream": False,
    "think": False,

    "options": {
        "temperature": 0,
        "num_ctx": 4096,
        "num_predict": 128
    }
}


# ==========================================
# 4. SEND REQUEST TO OLLAMA
# ==========================================

def test_ollama_connection():

    print("=" * 50)
    print("DOCUFLOW AI - LOCAL AI CONNECTION TEST")
    print("=" * 50)

    print(f"Model: {MODEL_NAME}")
    print(f"Server: {OLLAMA_URL}")
    print("\nSending request to local AI model...")

    start_time = time.perf_counter()

    try:

        # Convert the Python dictionary into JSON bytes.
        json_data = json.dumps(payload).encode("utf-8")

        # Create an HTTP POST request.
        api_request = request.Request(
            url=OLLAMA_URL,
            data=json_data,
            headers={
                "Content-Type": "application/json"
            },
            method="POST"
        )

        # Connect directly without using a network proxy.
        opener = request.build_opener(
            request.ProxyHandler({})
        )

        # Send the request and receive the response.
        with opener.open(api_request, timeout=180) as response:

            response_data = json.loads(
                response.read().decode("utf-8")
            )

        # Reject incomplete model responses.
        if response_data.get("done_reason") != "stop":
            raise ValueError("Model response did not finish normally.")

        # Extract the AI-generated message.
        ai_response = response_data["message"]["content"]

        # Convert the generated JSON into a dictionary.
        parsed_response = json.loads(ai_response)

        # Calculate total elapsed time.
        elapsed_time = time.perf_counter() - start_time

        # Define the exact expected result.
        expected_response = {
            "status": "success",
            "message": "DocuFlow AI is connected to Ollama."
        }

        print("\n===== AI RESPONSE =====")

        print(
            json.dumps(
                parsed_response,
                indent=4
            )
        )

        # Verify the model returned the correct result.
        if parsed_response == expected_response:

            print("\nConnection Test: PASSED")

        else:

            print("\nConnection Test: FAILED")
            print("The model returned unexpected information.")

        print(f"Total Time: {elapsed_time:.3f} seconds")

    except error.HTTPError as exc:

        print("\nConnection Test: FAILED")
        print(f"HTTP Error: {exc.code}")
        print(exc.read().decode("utf-8", errors="replace"))

    except error.URLError as exc:

        print("\nConnection Test: FAILED")
        print(f"Connection Error: {exc.reason}")
        print("Make sure the Ollama server is running.")

    except (ValueError, KeyError, TypeError) as exc:

        print("\nConnection Test: FAILED")
        print(f"Invalid Response: {exc}")

    except TimeoutError:

        print("\nConnection Test: FAILED")
        print("The request exceeded the timeout limit.")


# ==========================================
# 5. PROGRAM ENTRY POINT
# ==========================================

if __name__ == "__main__":

    test_ollama_connection()
