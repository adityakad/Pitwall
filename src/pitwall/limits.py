"""Keep a public demo inside the free Gemini quota: an answer cache and request limits.

Both are in memory, per process: fine for one small instance, reset on restart. The global
daily cap is what actually protects the quota; per-client limits only stop one visitor from
using all of it (client IPs come from proxy headers and can be spoofed).
"""

import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable

from pitwall.answer.models import AskResponse
from pitwall.answer.verify import normalise

MINUTE, DAY = 60.0, 86_400.0


class RateLimiter:
    def __init__(
        self,
        per_minute: int,
        per_day: int,
        daily_cap: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.per_minute, self.per_day, self.daily_cap = per_minute, per_day, daily_cap
        self._clock = clock
        self._clients: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()
        self._lock = threading.Lock()

    def check(self, client: str) -> str | None:
        """Record a request and return None, or return why it is refused (not recorded)."""
        now = self._clock()
        with self._lock:
            _prune(self._all, now - DAY)
            hits = self._clients.setdefault(client, deque())
            _prune(hits, now - DAY)
            if len(self._all) >= self.daily_cap:
                return "daily_cap"
            if len(hits) >= self.per_day:
                return "client_day"
            if sum(1 for t in hits if t > now - MINUTE) >= self.per_minute:
                return "client_minute"
            hits.append(now)
            self._all.append(now)
            if len(self._clients) > 10_000:  # forget idle clients
                self._clients = {c: h for c, h in self._clients.items() if h}
            return None


def _prune(times: deque[float], before: float) -> None:
    while times and times[0] <= before:
        times.popleft()


class AnswerCache:
    """LRU of answers by normalised question: repeat questions cost no quota."""

    def __init__(self, size: int) -> None:
        self.size = size
        self._items: OrderedDict[str, AskResponse] = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def key(question: str) -> str:
        return normalise(question).rstrip(" ?.!")

    def get(self, question: str) -> AskResponse | None:
        with self._lock:
            hit = self._items.get(self.key(question))
            if hit is None:
                return None
            self._items.move_to_end(self.key(question))
            return hit.model_copy(update={"cached": True})

    def put(self, response: AskResponse) -> None:
        if self.size <= 0:
            return
        with self._lock:
            self._items[self.key(response.question)] = response
            self._items.move_to_end(self.key(response.question))
            while len(self._items) > self.size:
                self._items.popitem(last=False)
