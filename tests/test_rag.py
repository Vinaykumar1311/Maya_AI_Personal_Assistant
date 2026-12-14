"""Document AI tests: extraction, chunking and vector search (offline)."""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.core.errors import ToolError
from app.rag.ingest import read_pdf, split_pages
from app.rag.store import HashEmbedder, RagStore
from tests.pdf_factory import make_pdf


def test_read_pdf_extracts_text_and_page(tmp_path):
    path = tmp_path / "sample.pdf"
    path.write_bytes(make_pdf("Neural networks learn patterns from data"))
    result = read_pdf(path, chunk_size=400, chunk_overlap=50)
    assert result.page_count == 1
    assert result.chunks
    assert "Neural networks" in result.chunks[0].text
    assert result.chunks[0].page == 1


def test_read_pdf_rejects_other_files(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("hello")
    with pytest.raises(ToolError):
        read_pdf(path)


def test_read_pdf_rejects_pdf_without_text(tmp_path):
    path = tmp_path / "blank.pdf"
    path.write_bytes(make_pdf(""))
    with pytest.raises(ToolError) as excinfo:
        read_pdf(path)
    assert "No text" in excinfo.value.message


def test_split_pages_keeps_page_numbers():
    text = "Sentence one. " * 120
    result = split_pages([(2, text)], chunk_size=300, chunk_overlap=50)
    assert len(result.chunks) > 1
    assert all(chunk.page == 2 for chunk in result.chunks)
    assert [chunk.index for chunk in result.chunks] == list(range(len(result.chunks)))


def test_vector_store_adds_searches_and_deletes(tmp_path):
    settings = Settings()
    store = RagStore(settings, embedder=HashEmbedder(), persist_dir=tmp_path / "chroma")

    from app.rag.ingest import PdfChunk

    store.add_chunks(
        document_id="doc-a",
        filename="rag.pdf",
        chunks=[
            PdfChunk(index=0, page=1, text="Retrieval augmented generation uses a vector store"),
            PdfChunk(index=1, page=4, text="Chunking splits a document into small passages"),
        ],
    )
    assert store.count() == 2

    hits = store.query("vector store retrieval", k=2)
    assert hits
    assert {hit.page for hit in hits} <= {1, 4}
    assert all(hit.filename == "rag.pdf" for hit in hits)

    store.delete_document("doc-a")
    assert store.count() == 0


def test_vector_store_empty_query_is_rejected(tmp_path):
    store = RagStore(Settings(), embedder=HashEmbedder(), persist_dir=tmp_path / "chroma2")
    with pytest.raises(ToolError):
        store.query("   ")


def test_vector_store_scopes_by_document(tmp_path):
    from app.rag.ingest import PdfChunk

    store = RagStore(Settings(), embedder=HashEmbedder(), persist_dir=tmp_path / "chroma3")
    store.add_chunks(document_id="one", filename="one.pdf", chunks=[PdfChunk(0, 1, "alpha beta gamma")])
    store.add_chunks(document_id="two", filename="two.pdf", chunks=[PdfChunk(0, 1, "alpha beta gamma")])
    hits = store.query("alpha", document_id="two")
    assert hits
    assert all(hit.document_id == "two" for hit in hits)
