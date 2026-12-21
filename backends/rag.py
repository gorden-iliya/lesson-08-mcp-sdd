"""RAG backend: the IT knowledge base, chunked, embedded and searched in an in-memory FAISS index.

The embedder is passed in, so the chunking, indexing and ranking logic runs in tests
with a fake embedder and no Titan call.
"""
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

import faiss
import numpy as np

Embedder = Callable[[str], list[float]]

MAX_SECTION_WORDS = 250  # Titan has no local tokenizer, so words stand in for tokens
OVERLAP_WORDS = 50


@dataclass(frozen=True)
class Chunk:
    source: str   # file name, so the model can cite it
    title: str    # the article's "# " heading, kept with every chunk
    section: str  # the "## " heading this chunk came from
    text: str     # what gets embedded and returned


def _windows(words: list[str]) -> list[list[str]]:
    if len(words) <= MAX_SECTION_WORDS:
        return [words]
    step = MAX_SECTION_WORDS - OVERLAP_WORDS
    return [words[start:start + MAX_SECTION_WORDS] for start in range(0, len(words) - OVERLAP_WORDS, step)]


def chunk_article(source: str, markdown: str) -> list[Chunk]:
    """Split one article on its ## headings; long sections are split again with overlap.

    The header block before the first ## (KB ID, owner, dates) is metadata, not content,
    so it isn't indexed.
    """
    lines = markdown.splitlines()
    title = next((line[2:].strip() for line in lines if line.startswith("# ")), Path(source).stem)
    sections: list[tuple[str, list[str]]] = []
    for line in lines:
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif sections:
            sections[-1][1].append(line)
    chunks = []
    for section, body in sections:
        for window in _windows(" ".join(body).split()):
            if window:
                chunks.append(Chunk(source, title, section, f"{title} - {section}\n{' '.join(window)}"))
    return chunks


def _unit_vectors(vectors: list[list[float]]) -> np.ndarray:
    # Unit-length vectors make FAISS inner product equal to cosine similarity.
    matrix = np.asarray(vectors, dtype="float32")
    faiss.normalize_L2(matrix)
    return matrix


class KnowledgeBase:
    """Chunks and their vectors; chunk i is at position i in the FAISS index."""

    def __init__(self, chunks: list[Chunk], embed: Embedder):
        if not chunks:
            raise ValueError("the knowledge base has no chunks to index")
        self._chunks = chunks
        self._embed = embed
        vectors = _unit_vectors([embed(chunk.text) for chunk in chunks])
        self._index = faiss.IndexFlatIP(vectors.shape[1])
        self._index.add(vectors)

    @classmethod
    def from_folder(cls, kb_dir: Path, embed: Embedder) -> "KnowledgeBase":
        chunks = [
            chunk
            for path in sorted(kb_dir.glob("*.md"))
            for chunk in chunk_article(path.name, path.read_text(encoding="utf-8"))
        ]
        return cls(chunks, embed)

    def __len__(self) -> int:
        return len(self._chunks)

    def search(self, query: str, top_k: int = 3) -> list[dict]:
        """The top_k chunks most similar to the query, best first, each with its score."""
        if not query.strip():
            raise ValueError("query must describe the problem or task; it was empty.")
        if top_k < 1:
            raise ValueError("top_k must be at least 1.")
        k = min(top_k, len(self._chunks))
        scores, positions = self._index.search(_unit_vectors([self._embed(query)]), k)
        return [
            {**asdict(self._chunks[pos]), "score": round(float(score), 4)}
            for score, pos in zip(scores[0], positions[0])
        ]


def make_titan_embedder(bedrock_runtime, model_id: str) -> Embedder:
    """The one Titan embedding call, bound to a bedrock-runtime client and model."""

    def embed(text: str) -> list[float]:
        response = bedrock_runtime.invoke_model(modelId=model_id, body=json.dumps({"inputText": text}))
        return json.loads(response["body"].read())["embedding"]

    return embed
