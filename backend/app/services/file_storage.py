# DOCUFLOW AI - SECURE PDF FILE STORAGE

import hashlib
import os
import stat
import tempfile
import unittest

from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO
from uuid import UUID, uuid4


PROJECT_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_STORAGE_ROOT = PROJECT_ROOT / "storage"

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024

CHUNK_SIZE = 64 * 1024


class FileStorageError(ValueError):
    """Raised when a file storage operation fails."""


# ==========================================
# 1. STORED FILE INFORMATION
# ==========================================

@dataclass(frozen=True)
class StoredPDF:

    storage_key: str
    file_size_bytes: int
    file_hash: str


# ==========================================
# 2. FILE STORAGE SERVICE
# ==========================================

class FileStorageService:

    def __init__(
        self,
        storage_root: str | Path = DEFAULT_STORAGE_ROOT
    ):

        self.storage_root = Path(storage_root).resolve()

        self.storage_root.mkdir(
            parents=True,
            exist_ok=True
        )

    @staticmethod
    def validate_ids(user_id, document_id):

        if not isinstance(user_id, UUID):
            raise FileStorageError(
                "User ID must be a UUID."
            )

        if not isinstance(document_id, UUID):
            raise FileStorageError(
                "Document ID must be a UUID."
            )

    # ======================================
    # 3. GENERATE SAFE STORAGE PATH
    # ======================================

    def build_storage_key(
        self,
        user_id: UUID,
        document_id: UUID
    ) -> str:

        self.validate_ids(user_id, document_id)

        return (
            f"documents/{user_id}/{document_id}.pdf"
        )

    def build_path(
        self,
        user_id: UUID,
        document_id: UUID
    ) -> Path:

        storage_key = self.build_storage_key(
            user_id, document_id
        )

        path = self.storage_root / storage_key

        # Inspect stable components individually. Resolving an incomplete path
        # can give inconsistent results on Windows while another upload creates
        # its parent directory.

        try:

            if self.storage_root.resolve(strict=True) != self.storage_root:
                raise FileStorageError("Unsafe storage path detected.")

            for component in (self.storage_root, path.parent.parent, path.parent, path):
                try:
                    info = component.lstat()
                except FileNotFoundError:
                    break
                if (
                    stat.S_ISLNK(info.st_mode)
                    or getattr(info, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT
                ):
                    raise FileStorageError("Unsafe storage path detected.")

        except (OSError, RuntimeError):

            raise FileStorageError(
                "Storage path resolution failed."
            ) from None

        return path

    # ======================================
    # 4. STORE PDF FILE
    # ======================================

    def store_pdf(
        self,
        user_id: UUID,
        document_id: UUID,
        source: BinaryIO
    ) -> StoredPDF:

        destination = self.build_path(
            user_id, document_id
        )

        if not callable(getattr(source, "read", None)):
            raise FileStorageError(
                "A readable binary stream is required."
            )

        temporary_path = None

        try:

            destination.parent.mkdir(
                parents=True,
                exist_ok=True
            )

            destination = self.build_path(
                user_id, document_id
            )

            if destination.exists():
                raise FileStorageError(
                    "Document file already exists."
                )

            hasher = hashlib.sha256()

            total_bytes = 0

            # Write into a temporary file first.
            # The final PDF is published only after validation.

            with tempfile.NamedTemporaryFile(
                mode="w+b",
                prefix=".upload-",
                suffix=".tmp",
                dir=destination.parent,
                delete=False
            ) as temporary:

                temporary_path = Path(temporary.name)

                while True:

                    chunk = source.read(CHUNK_SIZE)

                    if not isinstance(chunk, bytes):
                        raise FileStorageError(
                            "PDF source must provide binary data."
                        )

                    if not chunk:
                        break

                    total_bytes += len(chunk)

                    if total_bytes > MAX_FILE_SIZE_BYTES:
                        raise FileStorageError(
                            "PDF exceeds the 10 MiB storage limit."
                        )

                    temporary.write(chunk)

                    hasher.update(chunk)

                if total_bytes == 0:
                    raise FileStorageError(
                        "Empty PDF files are not allowed."
                    )

                # Verify the expected PDF file signature.

                temporary.seek(0)

                if temporary.read(5) != b"%PDF-":
                    raise FileStorageError(
                        "Invalid PDF file signature."
                    )

                temporary.flush()

                os.fsync(temporary.fileno())

            # Publish the completed file atomically.
            # os.link refuses to overwrite an existing file.

            os.link(temporary_path, destination)

            return StoredPDF(
                storage_key=self.build_storage_key(
                    user_id, document_id
                ),
                file_size_bytes=total_bytes,
                file_hash=hasher.hexdigest()
            )

        except FileExistsError:

            raise FileStorageError(
                "Document file already exists."
            ) from None

        except OSError:

            raise FileStorageError(
                "PDF storage operation failed."
            ) from None

        finally:

            # Remove temporary files after success or failure.

            if temporary_path is not None:

                temporary_path.unlink(
                    missing_ok=True
                )

    # ======================================
    # 5. RETRIEVE STORED PDF PATH
    # ======================================

    def get_pdf_path(
        self,
        user_id: UUID,
        document_id: UUID
    ) -> Path:

        path = self.build_path(
            user_id, document_id
        )

        if not path.is_file():
            raise FileStorageError(
                "Stored PDF was not found."
            )

        return path

    # ======================================
    # 6. DELETE STORED PDF
    # ======================================

    def delete_pdf(
        self,
        user_id: UUID,
        document_id: UUID
    ) -> bool:

        path = self.build_path(
            user_id, document_id
        )

        try:

            path.unlink()

            return True

        except FileNotFoundError:

            return False

        except OSError:

            raise FileStorageError(
                "PDF deletion failed."
            ) from None


# ==========================================
# 7. FILE STORAGE TESTS
# ==========================================

class FileStorageTests(unittest.TestCase):

    def setUp(self):

        from io import BytesIO
        from pypdf import PdfWriter

        self.temporary_directory = (
            tempfile.TemporaryDirectory()
        )

        self.addCleanup(
            self.temporary_directory.cleanup
        )

        self.storage = FileStorageService(
            self.temporary_directory.name
        )

        self.user_id = uuid4()

        self.document_id = uuid4()

        # Generate a valid synthetic PDF entirely in memory.

        writer = PdfWriter()

        writer.add_blank_page(
            width=595,
            height=842
        )

        buffer = BytesIO()

        writer.write(buffer)

        self.pdf_bytes = buffer.getvalue()

        writer.close()

    def save_pdf(self):

        from io import BytesIO

        return self.storage.store_pdf(
            self.user_id,
            self.document_id,
            BytesIO(self.pdf_bytes)
        )

    def test_valid_pdf_storage(self):

        stored = self.save_pdf()

        path = self.storage.get_pdf_path(
            self.user_id,
            self.document_id
        )

        self.assertEqual(
            path.read_bytes(),
            self.pdf_bytes
        )

        self.assertEqual(
            stored.file_size_bytes,
            len(self.pdf_bytes)
        )

        self.assertEqual(
            stored.file_hash,
            hashlib.sha256(
                self.pdf_bytes
            ).hexdigest()
        )

    def test_storage_key_format(self):

        stored = self.save_pdf()

        self.assertEqual(
            stored.storage_key,
            f"documents/{self.user_id}/{self.document_id}.pdf"
        )

    def test_account_path_isolation(self):

        self.save_pdf()

        with self.assertRaises(FileStorageError):

            self.storage.get_pdf_path(
                uuid4(),
                self.document_id
            )

    def test_redirected_account_directory_is_rejected(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        documents = self.storage.storage_root / "documents"
        documents.mkdir()
        account = documents / str(self.user_id)
        original_lstat = Path.lstat
        for info in (
            SimpleNamespace(st_mode=stat.S_IFLNK),
            SimpleNamespace(
                st_mode=stat.S_IFDIR,
                st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
            ),
        ):
            with self.subTest(info=info):
                def lstat(path, *args, **kwargs):
                    if path == account:
                        return info
                    return original_lstat(path, *args, **kwargs)

                with patch.object(Path, "lstat", lstat):
                    with self.assertRaisesRegex(FileStorageError, "Unsafe storage path"):
                        self.save_pdf()

    def test_existing_file_cannot_be_overwritten(self):

        from io import BytesIO

        self.save_pdf()

        with self.assertRaises(FileStorageError):

            self.storage.store_pdf(
                self.user_id,
                self.document_id,
                BytesIO(b"%PDF-replacement")
            )

        path = self.storage.get_pdf_path(
            self.user_id,
            self.document_id
        )

        self.assertEqual(
            path.read_bytes(),
            self.pdf_bytes
        )

    def test_invalid_pdf_signature(self):

        from io import BytesIO

        with self.assertRaises(FileStorageError):

            self.storage.store_pdf(
                self.user_id,
                self.document_id,
                BytesIO(b"This is not a PDF.")
            )

    def test_empty_file_rejected(self):

        from io import BytesIO

        with self.assertRaises(FileStorageError):

            self.storage.store_pdf(
                self.user_id,
                self.document_id,
                BytesIO(b"")
            )

    def test_oversized_file_rejected(self):

        from io import BytesIO

        oversized = (
            b"%PDF-"
            + b"x" * MAX_FILE_SIZE_BYTES
        )

        with self.assertRaises(FileStorageError):

            self.storage.store_pdf(
                self.user_id,
                self.document_id,
                BytesIO(oversized)
            )

    def test_nonbinary_stream_rejected(self):

        from io import StringIO

        with self.assertRaises(FileStorageError):

            self.storage.store_pdf(
                self.user_id,
                self.document_id,
                StringIO("Not binary data")
            )

    def test_invalid_identifiers_rejected(self):

        with self.assertRaises(FileStorageError):

            self.storage.build_storage_key(
                "../unsafe",
                self.document_id
            )

        with self.assertRaises(FileStorageError):

            self.storage.build_storage_key(
                self.user_id,
                "../../unsafe.pdf"
            )

    def test_missing_file_rejected(self):

        with self.assertRaises(FileStorageError):

            self.storage.get_pdf_path(
                self.user_id,
                self.document_id
            )

    def test_file_deletion(self):

        self.save_pdf()

        self.assertTrue(
            self.storage.delete_pdf(
                self.user_id,
                self.document_id
            )
        )

        self.assertFalse(
            self.storage.delete_pdf(
                self.user_id,
                self.document_id
            )
        )

    def test_failed_upload_cleanup(self):

        from io import BytesIO

        with self.assertRaises(FileStorageError):

            self.storage.store_pdf(
                self.user_id,
                self.document_id,
                BytesIO(b"Invalid document")
            )

        remaining_files = [
            path
            for path in self.storage.storage_root.rglob("*")
            if path.is_file()
        ]

        self.assertEqual(
            remaining_files,
            []
        )


# ==========================================
# 8. RUN TESTS
# ==========================================

if __name__ == "__main__":

    unittest.main(verbosity=2)
