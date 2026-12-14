"""Vector store for document chunks.

Chroma keeps the embeddings on disk. The embedding function is injectable, so
tests run offline with a deterministic embedder and the app uses a Hugging Face
sentence-transformer model.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, Sequence

from app.core.config import Settings, get_settings
from app.core.errors import ToolError

logger = logging.getLogger(__name__)

COLLECTION_NAME = "maya_documents"


class Embedder(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class HuggingFaceEmbedder:
    """Sentence-transformers embedder, loaded on first use.

    The model is downloaded once (about 90 MB). A clear error is raised when the
    download is not possible, because the rest of Maya still works.
    """

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is not None:
            return self._model
        try:
            from langchain_huggingface import HuggingFaceEmbeddings
        except ImportError as exc:  # pragma: no cover - dependency error
            raise ToolError(
                "langchain-huggingface is not installed. Run: pip install -r requirements.txt"
            ) from exc
        try:
            self._model = HuggingFaceEmbeddings(model_name=self.model_name)
        except Exception as exc:
            logger.exception("Embedding model could not be loaded")
            raise ToolError(
                "The embedding model could not be loaded. The first run needs internet "
                "access to download it. Check the connection and try again."
            ) from exc
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._load().embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._load().embed_query(text)


class HashEmbedder:
    """Small deterministic embedder for tests and offline checks."""

    dimensions = 32

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in (text or "").lower().split():
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            for index in range(self.dimensions):
                vector[index] += (digest[index] / 255.0) - 0.5
        norm = sum(value * value for value in vector) ** 0.5 or 1.0
        return [value / norm for value in vector]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


@dataclass
class SearchHit:
    text: str
    page: int
    filename: str
    document_id: str
    distance: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "page": self.page,
            "filename": self.filename,
            "document_id": self.document_id,
            "distance": round(self.distance, 4),
        }


class RagStore:
    """Persistent collection of document chunks."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        embedder: Embedder | None = None,
        persist_dir: Path | str | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.embedder = embedder or HuggingFaceEmbedder(self.settings.embedding_model)
        self.persist_dir = Path(persist_dir) if persist_dir else self.settings.chroma_dir
        self._client: Any = None

    def _collection(self) -> Any:
        if self._client is None:
            try:
                import chromadb
            except ImportError as exc:  # pragma: no cover - dependency error
                raise ToolError("chromadb is not installed. Run: pip install -r requirements.txt") from exc
            self.persist_dir.mkdir(parents=True, exist_ok=True)
            # Chroma sends anonymous usage statistics by default. This project is
            # local-only, so telemetry is off.
            from chromadb.config import Settings as ChromaSettings

            self._client = chromadb.PersistentClient(
                path=str(self.persist_dir),
                settings=ChromaSettings(anonymized_telemetry=False),
            )
        return self._client.get_or_create_collection(
            name=COLLECTION_NAME, metadata={"hnsw:space": "cosine"}
        )

    def add_chunks(
        self,
        *,
        document_id: str,
        filename: str,
        chunks: Sequence[Any],
    ) -> int:
        if not chunks:
            return 0
        texts = [chunk.text for chunk in chunks]
        embeddings = self.embedder.embed_documents(texts)
        collection = self._collection()
        collection.add(
            ids=[f"{document_id}:{chunk.index}" for chunk in chunks],
            documents=texts,
            embeddings=embeddings,
            metadatas=[
                {
                    "document_id": document_id,
                    "filename": filename,
                    "page": int(chunk.page),
                    "chunk_index": int(chunk.index),
                }
                for chunk in chunks
            ],
        )
        return len(texts)

    def query(
        self,
        question: str,
        *,
        k: int | None = None,
        document_id: str | None = None,
    ) -> list[SearchHit]:
        text = (question or "").strip()
        if not text:
            raise ToolError("A question is needed to search the document.")
        collection = self._collection()
        try:
            count = collection.count()
        except Exception:  # empty or unreadable collection
            return []
        if not count:
            return []
        where = {"document_id": document_id} if document_id else None
        result = collection.query(
            query_embeddings=[self.embedder.embed_query(text)],
            n_results=max(1, min(k or self.settings.retrieval_k, 10)),
            where=where,
        )
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        hits: list[SearchHit] = []
        for index, chunk_text in enumerate(documents):
            meta = metadatas[index] if index < len(metadatas) else {}
            distance = distances[index] if index < len(distances) else 0.0
            hits.append(
                SearchHit(
                    text=str(chunk_text),
                    page=int(meta.get("page") or 0),
                    filename=str(meta.get("filename") or ""),
                    document_id=str(meta.get("document_id") or ""),
                    distance=float(distance or 0.0),
                )
            )
        return hits

    def delete_document(self, document_id: str) -> None:
        try:
            self._collection().delete(where={"document_id": document_id})
        except Exception:
            logger.warning("Vector chunks for %s could not be deleted", document_id)

    def count(self) -> int:
        try:
            return int(self._collection().count())
        except Exception:
            return 0
