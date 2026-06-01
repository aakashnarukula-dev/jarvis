from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable


class Channel(ABC):
    """An inbound message transport: receive text, reply with text."""

    @abstractmethod
    def run(self, handler: Callable[[str], str]) -> None:
        """Listen for inbound messages, passing each to ``handler`` and
        sending its returned string back as the reply. Runs forever."""
        ...
