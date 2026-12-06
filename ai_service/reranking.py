from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Reranker:
    name: str
    score: Callable[[str, list[str]], list[float]]
