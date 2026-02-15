from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from ..models import Mention


class MentionCollector(ABC):
    @abstractmethod
    def collect(self, since: datetime | None = None, limit: int = 100) -> list[Mention]:
        raise NotImplementedError
