"""Pure chunker tests, validation tests, and one actual local embedding probe."""
import math
import unittest
from unittest.mock import patch
from backend.app.services.document_chunking import chunk_document, ChunkingError, source_digest
from backend.app.services.embedding_client import EmbeddingClient, EmbeddingError


class IndexingUnitTests(unittest.TestCase):
    def test_pages_and_bounds(self):
        text = "[PAGE 1]\n" + ("Invoice total amount 500. " * 100) + "\n\n[PAGE 2]\nमराठी माहिती आणि हिंदी जानकारी"
        chunks = chunk_document(text, 2)
        self.assertEqual(chunks, chunk_document(text, 2))
        self.assertEqual([c.chunk_index for c in chunks], list(range(len(chunks))))
        self.assertTrue(all(0 < len(c.content) <= 1000 for c in chunks))
        self.assertEqual(chunks[-1].page_number, 2)
        self.assertIn("मराठी", chunks[-1].content)
        self.assertTrue(all("मराठी" not in c.content for c in chunks[:-1]))

    def test_unbroken_text(self):
        chunks = chunk_document("[PAGE 1]\n" + "a" * 3000, 1)
        self.assertEqual([len(c.content) for c in chunks], [1000,1000,1000,450])

    def test_bad_source(self):
        for text, n in [("no markers",1),("[PAGE 2]\nhello",1),("[PAGE 1]\nx\n[PAGE 1]\ny",1),("[PAGE 1]\n",1),("[PAGE 1]\n" + "x"*400001,1)]:
            with self.subTest(n=n), self.assertRaises(ChunkingError):
                chunk_document(text,n)

    def test_digest_changes(self):
        self.assertNotEqual(source_digest("abc"),source_digest("abcd"))

    def test_invalid_vectors(self):
        for vector in [[0.0]*1024, [1.0]*1023, [float("nan")]*1024, [True]*1024]:
            with self.assertRaises(EmbeddingError):
                EmbeddingClient.normalize_vector(vector)

    def test_normalization(self):
        row = EmbeddingClient.normalize_vector([1.0]*1024)
        self.assertAlmostEqual(sum(x*x for x in row),1.0)

    def test_batch_and_model_change(self):
        client = EmbeddingClient()
        with patch.object(client,"model_digest",return_value="a"*64), patch.object(client,"_request",side_effect=lambda path, data: {"model":"bge-m3:latest","embeddings":[[1.0]*1024 for _ in data["input"]]}) as request:
            self.assertEqual(len(client.embed(["x"]*9,expected_digest="a"*64)),9)
            self.assertEqual(request.call_count,2)
        with patch.object(client,"model_digest",return_value="b"*64):
            with self.assertRaises(EmbeddingError):
                client.embed(["x"],expected_digest="a"*64)

    def test_real_local_model(self):
        client = EmbeddingClient()
        digest = client.model_digest()
        vectors = client.embed(["The invoice total is 500 rupees.", "बीजक की कुल राशि 500 रुपये है।", "A bird flies across the ocean."],expected_digest=digest)
        self.assertEqual(len(vectors),3)
        self.assertTrue(all(len(v)==1024 and abs(sum(x*x for x in v)-1)<1e-6 for v in vectors))
        print("PASS: Actual local BGE-M3 embeddings generated; dimensions and normalization verified.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
