"""Retrieval setups behind one interface: `Retriever.search(query, k) -> list[RetrievedChunk]`."""

from pitwall.retrieval.base import RetrievedChunk, Retriever
from pitwall.retrieval.factory import SETUPS, RetrievalComponents

__all__ = ["SETUPS", "RetrievalComponents", "RetrievedChunk", "Retriever"]
