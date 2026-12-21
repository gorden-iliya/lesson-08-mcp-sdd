"""RAG logic with a fake embedder: chunking, index alignment and ranking, no Titan call."""
import re
from pathlib import Path

import pytest

from backends import rag
from backends.rag import Chunk, KnowledgeBase, chunk_article

KB_DIR = Path(__file__).resolve().parent.parent / "data" / "it_kb"
VOCAB = ["password", "mfa", "okta", "webex", "license", "vpn", "slack", "laptop", "github", "reset"]


def fake_embed(text: str) -> list[float]:
    """Counts of a few keywords, plus a constant so no vector is all zeros."""
    words = re.findall(r"[a-z]+", text.lower())
    return [float(words.count(term)) for term in VOCAB] + [0.1]


ARTICLE = """# Sample Article

KB article ID: IT-KB-999
Owner team: IT

## Symptoms

Cannot log in.

## Steps

Reset the password in Okta.
"""


def test_chunks_split_on_headings_and_keep_the_title():
    chunks = chunk_article("sample.md", ARTICLE)
    assert [chunk.section for chunk in chunks] == ["Symptoms", "Steps"]
    assert all(chunk.title == "Sample Article" and chunk.source == "sample.md" for chunk in chunks)
    assert chunks[1].text == "Sample Article - Steps\nReset the password in Okta."


def test_header_metadata_is_not_indexed():
    assert not any("IT-KB-999" in chunk.text for chunk in chunk_article("sample.md", ARTICLE))


def test_long_section_is_split_with_overlap():
    words = [f"w{i}" for i in range(300)]
    chunks = chunk_article("long.md", "# Long\n\n## Body\n" + " ".join(words))
    first, second = (chunk.text.split("\n", 1)[1].split() for chunk in chunks)
    assert len(chunks) == 2
    assert len(first) == rag.MAX_SECTION_WORDS
    assert first[-rag.OVERLAP_WORDS:] == second[:rag.OVERLAP_WORDS]
    assert second[-1] == "w299"


def test_section_at_the_limit_stays_whole():
    body = " ".join(["word"] * rag.MAX_SECTION_WORDS)
    assert len(chunk_article("x.md", "# X\n## Body\n" + body)) == 1


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.from_folder(KB_DIR, fake_embed)


def test_every_article_is_indexed(kb):
    assert len(kb) == sum(len(chunk_article(p.name, p.read_text(encoding="utf-8"))) for p in KB_DIR.glob("*.md"))


def test_search_returns_top_k_with_metadata_sorted_by_score(kb):
    results = kb.search("webex license", top_k=4)
    assert len(results) == 4
    assert set(results[0]) == {"source", "title", "section", "text", "score"}
    assert [r["score"] for r in results] == sorted((r["score"] for r in results), reverse=True)
    assert results[0]["source"].startswith("webex_")


def test_default_top_k_is_three(kb):
    assert len(kb.search("vpn")) == 3


def test_metadata_stays_aligned_with_index_positions():
    chunks = [Chunk(f"{term}.md", term, "Steps", f"{term} {term}") for term in ["vpn", "slack", "laptop"]]
    kb = KnowledgeBase(chunks, fake_embed)
    for term in ["vpn", "slack", "laptop"]:
        assert kb.search(term, top_k=1)[0]["source"] == f"{term}.md"


def test_top_k_larger_than_the_index_returns_every_chunk():
    kb = KnowledgeBase([Chunk("a.md", "A", "S", "vpn"), Chunk("b.md", "B", "S", "slack")], fake_embed)
    assert len(kb.search("vpn", top_k=10)) == 2


@pytest.mark.parametrize("query, top_k", [("  ", 3), ("vpn", 0)])
def test_bad_search_input_is_an_error(kb, query, top_k):
    with pytest.raises(ValueError):
        kb.search(query, top_k)
