"""Document AI Agent: retrieval-augmented answers over indexed PDFs."""

from __future__ import annotations

from typing import Any

from app.agents.base import AgentRequest, AgentResult, BaseAgent
from app.core.errors import LLMError
from app.core.prompts import DOCUMENT
from app.rag.store import RagStore, SearchHit
from app.storage.db import Database


def _cite(hits: list[SearchHit]) -> list[str]:
    sources: list[str] = []
    for hit in hits:
        label = f"{hit.filename} p.{hit.page}" if hit.page else hit.filename
        if label and label not in sources:
            sources.append(label)
    return sources


def _chunk_view(hits: list[SearchHit]) -> list[dict[str, Any]]:
    return [
        {
            "index": index + 1,
            "page": hit.page,
            "filename": hit.filename,
            "distance": round(hit.distance, 4),
            "preview": hit.text[:280],
        }
        for index, hit in enumerate(hits)
    ]


def _excerpt_answer(filename: str, hits: list[SearchHit]) -> str:
    lines = [
        f"I could not reach the model, so here are the closest passages from **{filename}**.",
        "",
    ]
    for index, hit in enumerate(hits[:3], start=1):
        page = f" (page {hit.page})" if hit.page else ""
        lines.append(f"[{index}]{page} {hit.text[:400]}")
        lines.append("")
    return "\n".join(lines).strip()


class DocumentAgent(BaseAgent):
    agent_id = "document"
    label = "Document AI Agent"
    description = "Answers questions about an uploaded PDF, with page citations (RAG)."

    def __init__(self, engine, rag: RagStore, db: Database) -> None:
        super().__init__(engine)
        self.rag = rag
        self.db = db

    def handle(self, request: AgentRequest) -> AgentResult:
        documents = self.db.list_documents()
        if not documents:
            return self._result(
                self.agent_id,
                "No document is indexed yet. Upload a PDF in the Documents panel, then ask again.",
                metadata={"documents": 0},
            )

        requested_id = str(request.metadata.get("document_id") or "")
        document = self.db.get_document(requested_id) if requested_id else documents[0]
        if document is None:
            document = documents[0]

        hits = self.rag.query(request.message, document_id=document["id"])
        if not hits:
            return self._result(
                self.agent_id,
                f"I found no relevant text in **{document['filename']}** for that question. "
                "Try different words, or upload the PDF again.",
                metadata={"document": document["filename"], "documents": len(documents)},
            )

        blocks = "\n\n".join(
            f"[{index}] {hit.filename}, page {hit.page}\n{hit.text}"
            for index, hit in enumerate(hits, start=1)
        )
        prompt = (
            f"Question: {request.message.strip()}\n"
            f"Document: {document['filename']}\n\n"
            f"Retrieved chunks:\n{blocks}\n\n"
            "Answer using only these chunks. Cite with [n]."
        )
        try:
            response = self.generate(system=DOCUMENT, prompt=prompt, temperature=0.1)
            answer = response.text.strip() or _excerpt_answer(document["filename"], hits)
            provider, model = response.provider, response.model
        except LLMError:
            answer = _excerpt_answer(document["filename"], hits)
            provider, model = "", ""

        return AgentResult(
            agent=self.agent_id,
            answer=answer,
            sources=_cite(hits),
            metadata={
                "document": document["filename"],
                "document_id": document["id"],
                "chunks": _chunk_view(hits),
            },
            provider=provider,
            model=model,
        )
