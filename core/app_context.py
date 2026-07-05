"""AppContext: Dependency Injection container.
Holds all adapters and the event bus. Passed to plugins during initialization."""
from typing import Any, Dict, Optional
from core.event_bus import EventBus


class AppContext:
    """Lightweight DI container. Adapters are registered by name."""

    def __init__(self):
        self.event_bus = EventBus()
        self._adapters: Dict[str, Any] = {}

    def register_adapter(self, name: str, adapter: Any) -> None:
        """Register an adapter instance by name."""
        self._adapters[name] = adapter

    def get_adapter(self, name: str) -> Any:
        """Retrieve an adapter by name. Raises KeyError if not found."""
        if name not in self._adapters:
            raise KeyError(f"Adapter '{name}' not registered. Available: {list(self._adapters.keys())}")
        return self._adapters[name]

    def has_adapter(self, name: str) -> bool:
        return name in self._adapters
