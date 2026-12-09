"""Deterministic page-bounded chunking of the existing extracted-text format."""
from dataclasses import dataclass
import re
import hashlib

MAX_CHUNK_CHARS = 1000
OVERLAP_CHARS = 150
MAX_CHUNKS = 512
MAX_SOURCE_CHARS = 400_000
CHUNK_VERSION = 1
PAGE_MARKER = re.compile(r"^\[PAGE ([1-9][0-9]*)\]\r?\n", re.MULTILINE)


class ChunkingError(ValueError):
    pass


@dataclass(frozen=True)
class TextChunk:
    chunk_index: int
    page_number: int
    content: str


def source_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def chunk_document(text: str, page_count: int) -> list[TextChunk]:
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_SOURCE_CHARS or "\x00" in text:
        raise ChunkingError("Missing or oversized extracted text.")
    if type(page_count) is not int or not 1 <= page_count <= 20:
        raise ChunkingError("Invalid page count.")
    markers = list(PAGE_MARKER.finditer(text))
    if not markers or markers[0].start() != 0 or [int(m.group(1)) for m in markers] != list(range(1, page_count + 1)):
        raise ChunkingError("Missing or ambiguous page markers.")
    result = []
    for i, marker in enumerate(markers):
        stop = markers[i+1].start() if i+1 < len(markers) else len(text)
        page = " ".join(text[marker.end():stop].split())
        if not page:
            continue
        start = 0
        while start < len(page):
            end = min(start + MAX_CHUNK_CHARS, len(page))
            if end < len(page):
                split = page.rfind(" ", start + MAX_CHUNK_CHARS//2, end)
                if split != -1:
                    end = split
            content = page[start:end].strip()
            if content:
                if len(result) >= MAX_CHUNKS:
                    raise ChunkingError("Document exceeds the indexing chunk limit.")
                result.append(TextChunk(len(result), i+1, content))
            if end == len(page):
                break
            start = end - OVERLAP_CHARS
            # Move to a nearby word boundary without losing coverage.
            boundary = page.find(" ", start, min(end, start + 40))
            if boundary != -1:
                start = boundary + 1
    if not result:
        raise ChunkingError("No usable text to index.")
    return result
