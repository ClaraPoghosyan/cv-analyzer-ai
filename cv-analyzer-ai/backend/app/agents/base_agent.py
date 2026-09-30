"""Common agent contract: timing, logging and error normalisation."""

import time
from abc import ABC, abstractmethod
from typing import ClassVar, Generic, TypeVar

from pydantic import BaseModel

from app.exceptions import AppError
from app.services.ai_service import AIService
from app.utils.logger import get_logger

InputT = TypeVar("InputT")
OutputT = TypeVar("OutputT", bound=BaseModel)


class BaseAgent(ABC, Generic[InputT, OutputT]):
    """An independent unit of work with its own system prompt and typed input/output."""

    name: ClassVar[str]
    description: ClassVar[str]
    system_prompt: ClassVar[str]

    def __init__(self, ai_service: AIService) -> None:
        self.ai_service = ai_service
        self.logger = get_logger(f"agents.{self.__class__.__name__}")

    async def run(self, agent_input: InputT) -> OutputT:
        started = time.perf_counter()
        self.logger.info("agent_started", extra={"agent": self.name})
        try:
            result = await self.execute(agent_input)
        except AppError as exc:
            self.logger.warning(
                "agent_failed",
                extra={"agent": self.name, "error_code": exc.code, "duration_ms": self._elapsed_ms(started)},
            )
            raise
        except Exception:
            self.logger.exception("agent_failed", extra={"agent": self.name, "duration_ms": self._elapsed_ms(started)})
            raise
        self.logger.info("agent_completed", extra={"agent": self.name, "duration_ms": self._elapsed_ms(started)})
        return result

    @abstractmethod
    async def execute(self, agent_input: InputT) -> OutputT:
        """Agent-specific logic."""

    @staticmethod
    def _elapsed_ms(started: float) -> int:
        return int((time.perf_counter() - started) * 1000)
