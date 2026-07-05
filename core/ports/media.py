"""Port: media operations."""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import List


class IMedia(ABC):
    @abstractmethod
    def cut_into_chunks(self, input_file: Path, segment_seconds: int) -> List[Path]:
        ...

    @abstractmethod
    def list_existing_chunks(self) -> List[Path]:
        ...

    @abstractmethod
    def is_available(self) -> bool:
        ...
