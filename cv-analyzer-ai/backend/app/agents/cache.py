"""In-memory LRU + TTL cache for agent results (prevents repeated processing).

The two LLM extraction agents are the slowest and most expensive steps. When the same CV or
the same job description is analysed again (e.g. one CV against several jobs, or a retry), the
cached structured result is reused instead of calling the AI again.

Key = SHA-256 of (agent name, agent system prompt, input text). Including the prompt means a
prompt change automatically invalidates old entries. Values live only in process memory and
expire after `ttl_seconds`; nothing is written to disk (CVs contain personal data).
"""

import hashlib
import time
from collections import OrderedDict
from typing import TypeVar

from pydantic import BaseModel

from app.utils.logger import get_logger

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)


class AgentResultCache:
    def __init__(self, ttl_seconds: float, max_entries: int) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self._entries: OrderedDict[str, tuple[float, BaseModel]] = OrderedDict()
        self.hits = 0
        self.misses = 0

    @property
    def enabled(self) -> bool:
        return self.ttl_seconds > 0 and self.max_entries > 0

    @staticmethod
    def make_key(agent_name: str, system_prompt: str, payload: str) -> str:
        digest = hashlib.sha256()
        for part in (agent_name, system_prompt, payload):
            digest.update(part.encode("utf-8"))
            digest.update(b"\x00")
        return digest.hexdigest()

    def get(self, key: str, model: type[T]) -> T | None:
        if not self.enabled:
            return None
        entry = self._entries.get(key)
        if entry is None or time.monotonic() >= entry[0] or not isinstance(entry[1], model):
            if entry is not None:
                del self._entries[key]
            self.misses += 1
            return None
        self._entries.move_to_end(key)
        self.hits += 1
        return entry[1].model_copy(deep=True)  # callers must not mutate the cached copy

    def set(self, key: str, value: BaseModel) -> None:
        if not self.enabled:
            return
        self._entries[key] = (time.monotonic() + self.ttl_seconds, value.model_copy(deep=True))
        self._entries.move_to_end(key)
        while len(self._entries) > self.max_entries:
            self._entries.popitem(last=False)

    def __len__(self) -> int:
        return len(self._entries)
