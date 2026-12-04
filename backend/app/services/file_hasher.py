# DOCUFLOW AI - SHA-256 FILE HASHING SERVICE

import hashlib
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory


# ==========================================
# 1. CONFIGURATION
# ==========================================

# Match our existing PDF upload size limit.
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024

# Read files in 64 KiB chunks.
CHUNK_SIZE = 64 * 1024


# ==========================================
# 2. CUSTOM EXCEPTION
# ==========================================

class FileHashError(Exception):
    """Raised when a file cannot be safely hashed."""


# ==========================================
# 3. FILE HASHING SERVICE
# ==========================================

class FileHasher:

    def calculate_hash(self, file_path: str | Path) -> str:
        """
        Calculate the SHA-256 fingerprint of a file.

        The fingerprint depends on file contents,
        not the filename or storage location.
        """

        path = Path(file_path)

        if not path.is_file():
            raise FileHashError(
                "File does not exist or is not a regular file."
            )

        sha256 = hashlib.sha256()
        total_bytes = 0

        try:
            # Open in binary mode to preserve exact bytes.
            with path.open("rb") as file:

                while True:
                    chunk = file.read(CHUNK_SIZE)

                    if not chunk:
                        break

                    total_bytes += len(chunk)

                    if total_bytes > MAX_FILE_SIZE_BYTES:
                        raise FileHashError(
                            "File exceeds the 10 MiB size limit."
                        )

                    # Update the fingerprint incrementally.
                    sha256.update(chunk)

        except OSError as exc:
            raise FileHashError(
                "File could not be read."
            ) from exc

        if total_bytes == 0:
            raise FileHashError(
                "Empty files are not supported."
            )

        # Return the 64-character hexadecimal hash.
        return sha256.hexdigest()


# ==========================================
# 4. AUTOMATED TESTS
# ==========================================

class FileHasherTests(unittest.TestCase):

    def setUp(self):
        # Each test receives a separate temporary folder.
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.directory = Path(self.temp.name)
        self.hasher = FileHasher()

    def create_file(self, name: str, content: bytes) -> Path:
        path = self.directory / name
        path.write_bytes(content)
        return path

    def test_known_sha256_value(self):
        # SHA-256 of the bytes "abc" is a known test value.
        path = self.create_file("known.txt", b"abc")

        expected = (
            "ba7816bf8f01cfea414140de5dae2223"
            "b00361a396177a9cb410ff61f20015ad"
        )

        self.assertEqual(
            self.hasher.calculate_hash(path),
            expected
        )

    def test_identical_files_different_names(self):
        first = self.create_file(
            "invoice.pdf", b"identical document"
        )

        second = self.create_file(
            "invoice_copy.pdf", b"identical document"
        )

        self.assertEqual(
            self.hasher.calculate_hash(first),
            self.hasher.calculate_hash(second)
        )

    def test_modified_file_same_name(self):
        path = self.create_file(
            "invoice.pdf", b"original document"
        )

        original_hash = self.hasher.calculate_hash(path)

        path.write_bytes(b"modified document")

        modified_hash = self.hasher.calculate_hash(path)

        self.assertNotEqual(original_hash, modified_hash)

    def test_single_byte_difference(self):
        first = self.create_file(
            "first.pdf", b"Amount: 5000"
        )

        second = self.create_file(
            "second.pdf", b"Amount: 5001"
        )

        self.assertNotEqual(
            self.hasher.calculate_hash(first),
            self.hasher.calculate_hash(second)
        )

    def test_multiple_chunks(self):
        content = b"A" * (CHUNK_SIZE * 3 + 17)

        path = self.create_file("large.pdf", content)

        expected = hashlib.sha256(content).hexdigest()

        self.assertEqual(
            self.hasher.calculate_hash(path),
            expected
        )

    def test_empty_file_rejection(self):
        path = self.create_file("empty.pdf", b"")

        with self.assertRaisesRegex(
            FileHashError, "Empty files"
        ):
            self.hasher.calculate_hash(path)

    def test_missing_file_rejection(self):
        path = self.directory / "missing.pdf"

        with self.assertRaises(FileHashError):
            self.hasher.calculate_hash(path)

    def test_directory_rejection(self):
        with self.assertRaises(FileHashError):
            self.hasher.calculate_hash(self.directory)

    def test_maximum_allowed_size(self):
        path = self.directory / "maximum.pdf"

        with path.open("wb") as file:
            file.truncate(MAX_FILE_SIZE_BYTES)

        result = self.hasher.calculate_hash(path)

        self.assertRegex(result, r"^[0-9a-f]{64}$")

    def test_oversized_file_rejection(self):
        path = self.directory / "oversized.pdf"

        with path.open("wb") as file:
            file.truncate(MAX_FILE_SIZE_BYTES + 1)

        with self.assertRaisesRegex(
            FileHashError, "size limit"
        ):
            self.hasher.calculate_hash(path)


# ==========================================
# 5. RUN TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 60)
    print("DOCUFLOW AI - FILE HASHING SERVICE TEST")
    print("=" * 60, flush=True)

    unittest.main(verbosity=2)
