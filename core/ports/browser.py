"""Port: browser context management."""
from abc import ABC, abstractmethod
from typing import Any, Set


class IBrowser(ABC):
    @abstractmethod
    def create_context(self, profile: str, block_types: Set[str]) -> Any:
        ...

    @abstractmethod
    def close_context(self, ctx: Any) -> None:
        ...
