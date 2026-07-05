"""FeaturePlugin Abstract Base Class.
Every feature must implement this interface to be auto-discovered."""
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from core.app_context import AppContext


class FeaturePlugin(ABC):
    """Standard interface for all feature plugins."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable name for logging."""
        ...

    @abstractmethod
    def initialize(self, ctx: "AppContext") -> None:
        """Called once at startup. Register event handlers, store adapter refs."""
        ...

    def shutdown(self) -> None:
        """Optional cleanup on app exit."""
        pass
