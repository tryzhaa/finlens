"""Keyword (BM25), vector and hybrid ranking over a set of pages. BM25 and rrf follow malrag."""
from dataclasses import dataclass

import numpy as np
import regex
from rank_bm25 import BM25Okapi

_TOKEN = regex.compile(r"[\p{L}\p{M}\p{N}]+")


@dataclass(frozen=True)
class PageRow:
    id: int
    document_id: int
    page: int
    text: str
    embedding: list[float]


def rrf(rankings: list[list[int]], k: int = 60) -> list[tuple[int, float]]:
    """score(d) = sum over rankings of 1/(k + rank), rank from 1. Ties keep first-appearance order."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for position, item in enumerate(ranking, 1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + position)
    return sorted(scores.items(), key=lambda pair: -pair[1])


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.casefold()) or [""]  # BM25Okapi cannot take an empty page


def _order(scores) -> list[int]:
    return sorted(range(len(scores)), key=lambda i: (-float(scores[i]), i))


def rank(query: str, rows: list[PageRow], embedder, method: str) -> list[PageRow]:
    """All rows, best first. method is "keyword", "vector" or "hybrid"."""
    if method not in ("keyword", "vector", "hybrid"):
        raise ValueError(f"unknown method: {method}")
    if not rows:
        return []
    rankings = []
    if method != "vector":
        rankings.append(_order(BM25Okapi([_tokens(r.text) for r in rows]).get_scores(_tokens(query))))
    if method != "keyword":
        [wanted] = embedder.embed([f"search_query: {query}"])
        matrix = np.array([r.embedding for r in rows])
        norms = np.linalg.norm(matrix, axis=1) * np.linalg.norm(wanted)
        rankings.append(_order(matrix @ np.array(wanted) / np.where(norms, norms, 1)))
    order = [i for i, _ in rrf(rankings)] if len(rankings) == 2 else rankings[0]
    return [rows[i] for i in order]
