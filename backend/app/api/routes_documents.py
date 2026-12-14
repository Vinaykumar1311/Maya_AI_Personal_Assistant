"""Document upload, listing and deletion."""

from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.core.errors import MayaError
from app.deps import get_services
from app.rag.ingest import read_pdf

router = APIRouter(prefix="/api/documents", tags=["documents"])

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
READ_BLOCK_BYTES = 1024 * 1024


@router.get("")
def list_documents() -> dict:
    services = get_services()
    return {
        "documents": services.db.list_documents(),
        "embedding_model": services.settings.embedding_model,
        "chunks_indexed": services.rag.count(),
    }


@router.post("")
def upload_document(file: UploadFile = File(...)) -> dict:
    services = get_services()
    name = (file.filename or "document.pdf").strip()
    if not name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files can be uploaded.")

    # Read in blocks so a large upload cannot fill memory before the size check.
    buffer = bytearray()
    while True:
        block = file.file.read(READ_BLOCK_BYTES)
        if not block:
            break
        buffer.extend(block)
        if len(buffer) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="The file is larger than 20 MB.")
    payload = bytes(buffer)
    if not payload:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if not payload.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="This file is not a valid PDF.")

    document_id = uuid.uuid4().hex
    settings = services.settings
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    path = settings.uploads_dir / f"{document_id}.pdf"
    path.write_bytes(payload)

    try:
        ingested = read_pdf(
            path,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )
        services.rag.add_chunks(
            document_id=document_id,
            filename=name,
            chunks=ingested.chunks,
        )
    except MayaError as exc:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception:  # embedding download, disk or Chroma failure
        # The detail stays in the log: it can contain local paths.
        logger.exception("Document indexing failed for %s", name)
        path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=503,
            detail=(
                "The document could not be indexed. The embedding model may need a "
                "one-time download. Check the server log for the detail."
            ),
        ) from None

    record = services.db.save_document(
        document_id=document_id,
        filename=name,
        pages=ingested.page_count,
        chunks=len(ingested.chunks),
        size_bytes=len(payload),
    )
    return {"ok": True, "document": record}


@router.delete("/{document_id}")
def delete_document(document_id: str) -> dict:
    services = get_services()
    if services.db.get_document(document_id) is None:
        raise HTTPException(status_code=404, detail="Document not found")
    services.rag.delete_document(document_id)
    services.db.delete_document(document_id)
    (services.settings.uploads_dir / f"{document_id}.pdf").unlink(missing_ok=True)
    return {"status": "deleted", "document_id": document_id}
