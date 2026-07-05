"""In-memory synchronous Event Bus (Pub/Sub pattern).
Features communicate ONLY through events, never direct imports."""
from typing import Callable, Dict, List, Any


class EventBus:
    """Centralized event dispatcher. Synchronous, in-memory."""

    def __init__(self):
        self._subscribers: Dict[str, List[Callable]] = {}

    def subscribe(self, event_type: str, handler: Callable) -> None:
        """Register a handler for an event type."""
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
        self._subscribers[event_type].append(handler)

    def publish(self, event_type: str, data: Any = None) -> None:
        """Publish an event. All subscribers are called synchronously."""
        handlers = self._subscribers.get(event_type, [])
        for handler in handlers:
            try:
                handler(data)
            except Exception as e:
                print(f"[EventBus] Error in handler for '{event_type}': {e}")

    def clear(self) -> None:
        """Remove all subscriptions."""
        self._subscribers.clear()

    def subscribers_for(self, event_type: str) -> int:
        """Return count of subscribers for an event type."""
        return len(self._subscribers.get(event_type, []))
