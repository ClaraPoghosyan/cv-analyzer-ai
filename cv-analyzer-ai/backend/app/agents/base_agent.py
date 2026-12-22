"""Common agent contract: typed input/output validation, timing, logging and error normalisation.

Every one of the six agents subclasses `BaseAgent` and declares:

* `name` / `description`    - shown in the live progress UI and in logs;
* `input_type` / `output_type` - the data contract. `run()` checks the input before
  `execute()` and re-validates the output after it, so a broken agent can never hand
  malformed data to the next agent in the pipeline.
"""

import time
from abc import ABC, abstractmethod
from typing import Any, ClassVar, Generic, TypeVar

from pydantic import BaseModel, ValidationError

from app.exceptions import AgentContractError, AppError
from app.services.ai_service import AIService
from app.utils.logger import get_logger

InputT = TypeVar("InputT")
OutputT = TypeVar("OutputT", bound=BaseModel)


class BaseAgent(ABC, Generic[InputT, OutputT]):
    """An independent unit of work with a single responsibility and typed input/output."""

    name: ClassVar[str]
    description: ClassVar[str]
    input_type: ClassVar[type[Any]]
    output_type: ClassVar[type[BaseModel]]
    system_prompt: ClassVar[str] = ""

    def __init__(self, ai_service: AIService | None = None) -> None:
        self.ai_service = ai_service
        self.logger = get_logger(f"agents.{self.__class__.__name__}")

    async def run(self, agent_input: InputT) -> OutputT:
        started = time.perf_counter()
        self._validate_input(agent_input)
        self.logger.info("agent_started", extra={"agent": self.name})
        try:
            result = await self.execute(agent_input)
            result = self._validate_output(result)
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

    def _validate_input(self, agent_input: object) -> None:
        if not isinstance(agent_input, self.input_type):
            self.logger.error(
                "agent_contract_violation",
                extra={"agent": self.name, "side": "input", "got": type(agent_input).__name__},
            )
            raise AgentContractError(f"{self.name} received invalid input.")
        if isinstance(agent_input, str) and not agent_input.strip():
            raise AgentContractError(f"{self.name} received empty input.")

    def _validate_output(self, result: object) -> OutputT:
        if not isinstance(result, self.output_type):
            self.logger.error(
                "agent_contract_violation",
                extra={"agent": self.name, "side": "output", "got": type(result).__name__},
            )
            raise AgentContractError(f"{self.name} produced invalid output.")
        try:
            # Re-validate: models built with model_copy()/model_construct() skip validation.
            self.output_type.model_validate(result.model_dump())
        except ValidationError as exc:
            self.logger.error(
                "agent_contract_violation",
                extra={"agent": self.name, "side": "output", "error_count": exc.error_count()},
            )
            raise AgentContractError(f"{self.name} produced invalid output.") from exc
        return result  # type: ignore[return-value]

    @staticmethod
    def _elapsed_ms(started: float) -> int:
        return int((time.perf_counter() - started) * 1000)
