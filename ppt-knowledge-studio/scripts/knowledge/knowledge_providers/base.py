from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class KnowledgeHit:
    chunk_id: str
    source_id: str
    title: str
    text: str
    score: float
    provider: str
    document_name: str = ""
    location: str = ""
    query_id: str = ""
    query: str = ""
    purpose: str = ""
    slide_numbers: List[int] = field(default_factory=list)
    raw_metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class KnowledgeProvider(ABC):
    @abstractmethod
    def search(
        self,
        query: str,
        *,
        images: Optional[List[str]] = None,
        query_id: str = "",
        purpose: str = "",
        slide_numbers: Optional[List[int]] = None,
    ) -> List[KnowledgeHit]:
        """Return normalized knowledge fragments for one query."""
