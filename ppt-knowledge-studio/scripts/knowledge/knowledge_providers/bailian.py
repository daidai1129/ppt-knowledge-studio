from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any, Callable, Dict, List, Optional
import urllib.error
import urllib.request

from .base import KnowledgeHit, KnowledgeProvider


DEFAULT_RUNTIME_HOME = "~/.ppt-knowledge-studio"
DEFAULT_REGION = "cn-beijing"
RETRYABLE_STATUS_CODES = {408, 409, 425, 429, 500, 502, 503, 504}
KNOWLEDGE_ENV_FIELDS = (
    "DASHSCOPE_API_KEY",
    "BAILIAN_WORKSPACE_ID",
    "BAILIAN_KNOWLEDGE_AGENT_ID",
    "BAILIAN_KNOWLEDGE_BASE_URL",
)


def runtime_home() -> Path:
    return Path(os.getenv("PPT_KNOWLEDGE_STUDIO_HOME", DEFAULT_RUNTIME_HOME)).expanduser()


def knowledge_env_path() -> Path:
    override = os.getenv("PPT_KNOWLEDGE_STUDIO_KNOWLEDGE_ENV_FILE")
    return Path(override).expanduser() if override else runtime_home() / "knowledge.env"


def load_knowledge_env(path: Optional[Path] = None) -> None:
    env_path = path or knowledge_env_path()
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key not in KNOWLEDGE_ENV_FIELDS or os.getenv(key):
            continue
        os.environ[key] = value.strip().strip('"').strip("'")


class BailianKnowledgeProvider(KnowledgeProvider):
    """Alibaba Bailian Knowledge Search service adapter."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        workspace_id: Optional[str] = None,
        service_id: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 60.0,
        max_attempts: int = 3,
        opener: Callable[..., Any] = urllib.request.urlopen,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        load_knowledge_env()
        self.api_key = api_key or os.getenv("DASHSCOPE_API_KEY", "")
        self.workspace_id = workspace_id or os.getenv("BAILIAN_WORKSPACE_ID", "")
        self.service_id = service_id or os.getenv("BAILIAN_KNOWLEDGE_AGENT_ID", "")
        configured_base = base_url or os.getenv("BAILIAN_KNOWLEDGE_BASE_URL", "")
        self.base_url = configured_base.rstrip("/") if configured_base else self._default_base_url()
        self.timeout = timeout
        self.max_attempts = max_attempts
        self._opener = opener
        self._sleep = sleep
        self._validate_config()

    def _default_base_url(self) -> str:
        if not self.workspace_id:
            return ""
        return f"https://{self.workspace_id}.{DEFAULT_REGION}.maas.aliyuncs.com"

    def _validate_config(self) -> None:
        missing = []
        if not self.api_key:
            missing.append("DASHSCOPE_API_KEY")
        if not self.workspace_id:
            missing.append("BAILIAN_WORKSPACE_ID")
        if not self.service_id:
            missing.append("BAILIAN_KNOWLEDGE_AGENT_ID")
        if missing:
            raise ValueError(
                "Missing Bailian knowledge configuration: " + ", ".join(missing) + 
                f". Configure {knowledge_env_path()} or process environment variables."
            )
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/api/v1/indices/knowledge/search"

    def search(
        self,
        query: str,
        *,
        images: Optional[List[str]] = None,
        query_id: str = "",
        purpose: str = "",
        slide_numbers: Optional[List[int]] = None,
    ) -> List[KnowledgeHit]:
        query = query.strip()
        if not query:
            raise ValueError("Knowledge search query must not be empty.")
        payload = {
            "agent_id": self.service_id,
            "query": query,
            "images": images or [],
        }
        result = self._request_json(payload)
        if not result.get("success") or int(result.get("status_code", 200)) >= 400:
            code = result.get("code") or result.get("status") or "Unknown"
            message = result.get("message") or "Bailian knowledge search failed"
            raise RuntimeError(f"Bailian knowledge search failed: {code}: {message}")
        nodes = result.get("data", {}).get("nodes", [])
        if not isinstance(nodes, list):
            raise RuntimeError("Bailian response data.nodes must be an array.")
        return [
            self._normalize_node(
                node,
                query=query,
                query_id=query_id,
                purpose=purpose,
                slide_numbers=slide_numbers or [],
            )
            for node in nodes
            if isinstance(node, dict) and str(node.get("text", "")).strip()
        ]

    def _request_json(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "knowledge-ppt/0.1",
            },
        )
        last_error: Optional[Exception] = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                with self._opener(request, timeout=self.timeout) as response:
                    body = response.read().decode("utf-8")
                parsed = json.loads(body)
                if not isinstance(parsed, dict):
                    raise RuntimeError("Bailian response must be a JSON object.")
                return parsed
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code not in RETRYABLE_STATUS_CODES or attempt == self.max_attempts:
                    detail = exc.read(1200).decode("utf-8", "replace")
                    raise RuntimeError(f"Bailian HTTP {exc.code}: {detail}") from exc
                self._sleep(self._retry_delay(attempt, exc.headers.get("Retry-After")))
            except (urllib.error.URLError, TimeoutError) as exc:
                last_error = exc
                if attempt == self.max_attempts:
                    raise RuntimeError(f"Bailian request failed: {exc}") from exc
                self._sleep(self._retry_delay(attempt, None))
        raise RuntimeError(f"Bailian request failed: {last_error}")

    @staticmethod
    def _retry_delay(attempt: int, retry_after: Optional[str]) -> float:
        if retry_after:
            try:
                return min(60.0, max(0.0, float(retry_after)))
            except ValueError:
                pass
        return min(30.0, float(2**attempt))

    @staticmethod
    def _normalize_node(
        node: Dict[str, Any],
        *,
        query: str,
        query_id: str,
        purpose: str,
        slide_numbers: List[int],
    ) -> KnowledgeHit:
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        text = str(node.get("text") or metadata.get("content") or "").strip()
        source_id = str(metadata.get("doc_id") or metadata.get("source_id") or "").strip()
        raw_chunk_id = str(metadata.get("_id") or metadata.get("chunk_id") or "").strip()
        if not raw_chunk_id:
            raw_chunk_id = "chunk_" + hashlib.sha256(
                f"{source_id}\n{text}".encode("utf-8")
            ).hexdigest()[:20]
        if not source_id:
            source_id = raw_chunk_id
        title = str(metadata.get("title") or metadata.get("doc_name") or source_id).strip()
        document_name = str(metadata.get("doc_name") or title).strip()
        location = str(
            metadata.get("location")
            or metadata.get("page")
            or metadata.get("page_number")
            or ""
        ).strip()
        return KnowledgeHit(
            chunk_id=raw_chunk_id,
            source_id=source_id,
            title=title,
            document_name=document_name,
            location=location,
            text=text,
            score=float(node.get("score") or 0.0),
            provider="aliyun-bailian-search",
            query_id=query_id,
            query=query,
            purpose=purpose,
            slide_numbers=list(slide_numbers),
            raw_metadata=metadata,
        )
