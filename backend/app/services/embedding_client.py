"""Local-only Ollama dense embeddings, with strict validation and model identity."""
import json
import math
import re
from urllib import request

MODEL_NAME = "bge-m3:latest"
EMBEDDING_DIMENSIONS = 1024
BATCH_SIZE = 8
BASE_URL = "http://127.0.0.1:11434"


class EmbeddingError(RuntimeError):
    pass


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise EmbeddingError("Unexpected Ollama redirect.")


class EmbeddingClient:
    def __init__(self):
        self.opener = request.build_opener(request.ProxyHandler({}), NoRedirect())

    def _request(self, path, payload=None):
        # No user-controlled URL, no proxy and no redirect outside this host.
        req = request.Request(BASE_URL + path,
            data=None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="GET" if payload is None else "POST")
        try:
            with self.opener.open(req, timeout=120) as res:
                if res.geturl() != BASE_URL + path:
                    raise EmbeddingError("Unexpected Ollama response URL.")
                raw = res.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise EmbeddingError("Ollama response is too large.")
                return json.loads(raw)
        except (OSError, ValueError, TypeError) as exc:
            raise EmbeddingError("Local embedding service unavailable or invalid.") from exc

    def model_digest(self):
        data = self._request("/api/tags")
        if not isinstance(data, dict) or not isinstance(data.get("models"), list):
            raise EmbeddingError("Invalid Ollama model listing.")
        for model in data["models"]:
            if isinstance(model, dict) and model.get("name", model.get("model")) == MODEL_NAME:
                digest = model.get("digest")
                if isinstance(digest, str):
                    digest = digest.removeprefix("sha256:")
                    if re.fullmatch("[0-9a-f]{64}", digest):
                        return digest
        raise EmbeddingError("Required embedding model is not installed.")

    @staticmethod
    def normalize_vector(vector):
        if not isinstance(vector, list) or len(vector) != EMBEDDING_DIMENSIONS:
            raise EmbeddingError("Unexpected embedding dimensions.")
        if any(type(x) not in (float, int) or not math.isfinite(x) or abs(x) > 1e6 for x in vector):
            raise EmbeddingError("Invalid embedding values.")
        norm = math.sqrt(sum(x*x for x in vector))
        if not math.isfinite(norm) or norm <= 1e-12:
            raise EmbeddingError("Invalid embedding norm.")
        return [float(x/norm) for x in vector]

    def embed(self, texts, *, expected_digest):
        if not isinstance(texts, list) or not 1 <= len(texts) <= 512 or any(not isinstance(t,str) or not t.strip() or len(t)>4000 for t in texts):
            raise EmbeddingError("Invalid embedding input.")
        if self.model_digest() != expected_digest:
            raise EmbeddingError("Embedding model changed.")
        vectors = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start:start+BATCH_SIZE]
            response = self._request("/api/embed", {"model": MODEL_NAME, "input": batch, "truncate": False, "keep_alive": "2m"})
            if not isinstance(response, dict) or response.get("model") not in (MODEL_NAME, "bge-m3"):
                raise EmbeddingError("Unexpected embedding model.")
            rows = response.get("embeddings")
            if not isinstance(rows,list) or len(rows) != len(batch):
                raise EmbeddingError("Unexpected embedding count.")
            vectors.extend(self.normalize_vector(row) for row in rows)
        if self.model_digest() != expected_digest:
            raise EmbeddingError("Embedding model changed during indexing.")
        return vectors
