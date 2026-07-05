"""Port: state persistence."""
from abc import ABC, abstractmethod
from typing import Dict, Any


class IStorage(ABC):
    @abstractmethod
    def read_ledger(self) -> Dict[tuple, Any]:
        ...

    @abstractmethod
    def record(self, profile: str, phase: str, status: str, **extra) -> None:
        ...

    @abstractmethod
    def clear(self) -> None:
        ...
