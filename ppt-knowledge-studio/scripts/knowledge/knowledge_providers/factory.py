from __future__ import annotations

from .bailian import BailianKnowledgeProvider
from .base import KnowledgeProvider


def create_knowledge_provider(name: str = "bailian", **kwargs) -> KnowledgeProvider:
    normalized = name.strip().lower()
    if normalized in {"bailian", "aliyun-bailian", "aliyun"}:
        return BailianKnowledgeProvider(**kwargs)
    raise ValueError(f"Unsupported knowledge provider: {name}")
