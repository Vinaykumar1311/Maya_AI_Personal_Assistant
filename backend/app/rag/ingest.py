"""PDF text extraction and chunking.

Page numbers are kept with every chunk, so an answer can cite a real page.
Scanned PDFs have no text layer; this project does not claim OCR support.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import ToolError

logger = logging.getLogger(__name__)


@dataclass
class PdfChunk:
    index: int
    page: int
    text: str


@dataclass
class IngestResult:
    chunks: list[PdfChunk]
    page_count: int
    total_chars: int


def extract_pages(path: Path) -> list[tuple[int, str]]:
    """Return (page_number, text) for every page that has text."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dependency error
        raise ToolError("pypdf is not installed. Run: pip install -r requirements.txt") from exc

    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        raise ToolError("This file could not be read as a PDF.") from exc

    pages: list[tuple[int, str]] = []
    for number, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:  # one bad page must not stop the whole document
            logger.warning("Page %s of %s could not be read", number, path.name)
            text = ""
        if text.strip():
            pages.append((number, text))
    return pages


def split_pages(
    pages: list[tuple[int, str]],
    *,
    chunk_size: int = 1000,
    chunk_overlap: int = 150,
) -> IngestResult:
    """Split page text into overlapping chunks, keeping page numbers."""
    try:
        from langchain_text_splitters import RecursiveCharacterTextSplitter
    except ImportError as exc:  # pragma: no cover - dependency error
        raise ToolError(
            "langchain-text-splitters is not installed. Run: pip install -r requirements.txt"
        ) from exc

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max(200, chunk_size),
        chunk_overlap=max(0, min(chunk_overlap, max(200, chunk_size) // 2)),
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks: list[PdfChunk] = []
    total_chars = 0
    for page_number, text in pages:
        total_chars += len(text)
        for piece in splitter.split_text(text):
            clean = piece.strip()
            if not clean:
                continue
            chunks.append(PdfChunk(index=len(chunks), page=page_number, text=clean))
    return IngestResult(chunks=chunks, page_count=len(pages), total_chars=total_chars)


def read_pdf(path: Path, *, chunk_size: int = 1000, chunk_overlap: int = 150) -> IngestResult:
    if not path.exists():
        raise ToolError("The uploaded file was not found on disk.")
    if path.suffix.lower() != ".pdf":
        raise ToolError("Only PDF files can be indexed.")
    pages = extract_pages(path)
    if not pages:
        raise ToolError(
            "No text was found in this PDF. It may be a scanned image; OCR is not supported."
        )
    return split_pages(pages, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
