"""Keep a public demo inside the free Gemini quota: caches of what was asked, and request limits.

Both are in memory, per process: fine for one small instance, reset on restart. The global
daily cap is what actually protects the quota; per-client limits only stop one visitor from
using all of it (client IPs come from proxy headers and can be spoofed).
"""

import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Iterable

from pitwall.answer.models import AskResponse
from pitwall.answer.verify import normalise
from pitwall.rephrased import find, meaning
from pitwall.stewards.models import Verdict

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
        # Only accepted requests are kept, and only for a day, so neither can outgrow the daily
        # cap, however many addresses ask.
        self._all: deque[tuple[float, str]] = deque()
        self._clients: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, client: str) -> str | None:
        """Record a request and return None, or return why it is refused (not recorded)."""
        now = self._clock()
        with self._lock:
            self._forget(now - DAY)
            hits = self._clients.get(client, ())
            if len(self._all) >= self.daily_cap:
                return "daily_cap"
            if len(hits) >= self.per_day:
                return "client_day"
            if sum(1 for t in hits if t > now - MINUTE) >= self.per_minute:
                return "client_minute"
            self._all.append((now, client))
            self._clients.setdefault(client, deque()).append(now)
            return None

    def _forget(self, before: float) -> None:
        while self._all and self._all[0][0] <= before:
            _, client = self._all.popleft()
            hits = self._clients[client]
            hits.popleft()  # its oldest: both lists are in order of time
            if not hits:
                del self._clients[client]


class AnswerCache:
    """LRU of answers by normalised question: repeat questions cost no quota. `prepared` answers
    are always there, whatever else is asked. `season`: the one a question is about when it
    doesn't say."""

    def __init__(self, size: int, prepared: Iterable[AskResponse] = (), season: int = 0) -> None:
        self.size, self.season = size, season
        self._prepared = {self.key(r.question): r for r in prepared}
        self._items: OrderedDict[str, AskResponse] = OrderedDict()
        self._meanings = {
            key: meaning(r.question, season) for key, r in self._prepared.items() if not r.refused
        }
        self._lock = threading.Lock()

    @property
    def prepared(self) -> int:
        return len(self._prepared)

    @staticmethod
    def key(question: str) -> str:
        return normalise(question).rstrip(" ?.!")

    def get(self, question: str) -> AskResponse | None:
        key = self.key(question)
        with self._lock:
            hit = self._prepared.get(key) or self._items.get(key)
            if hit is None:
                return None
            if key in self._items:
                self._items.move_to_end(key)
            return hit.model_copy(update={"cached": True})

    def alike(self, question: str) -> list[AskResponse]:
        """Answers to questions that ask the same in other words, likeliest first. Only real
        answers: that one wording found nothing doesn't mean that another won't."""
        with self._lock:
            known = find(question, self._meanings, self.season)
            hits = [self._prepared.get(key) or self._items[key] for key in known]
        return [
            hit.model_copy(update={"question": question, "same_as": hit.question, "cached": True})
            for hit in hits
        ]

    def put(self, response: AskResponse) -> None:
        if self.size <= 0:
            return
        key = self.key(response.question)
        with self._lock:
            self._items[key] = response
            self._items.move_to_end(key)
            if not response.refused:
                self._meanings[key] = meaning(response.question, self.season)
            while len(self._items) > self.size:
                self._drop(next(iter(self._items)))

    def forget(self, question: str) -> None:
        """The next visitor gets a new answer. Prepared ones stay: those were checked."""
        with self._lock:
            if (key := self.key(question)) in self._items:
                self._drop(key)

    def _drop(self, key: str) -> None:
        del self._items[key]
        if key not in self._prepared:
            self._meanings.pop(key, None)


class VerdictCache:
    """LRU of verdicts on incidents. Only the very same words get the same verdict: a small
    difference in what happened can turn it round."""

    def __init__(self, size: int, prepared: Iterable[Verdict] = ()) -> None:
        self.size = size
        self._prepared = {AnswerCache.key(v.incident): v for v in prepared}
        self._items: OrderedDict[str, Verdict] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, incident: str) -> Verdict | None:
        key = AnswerCache.key(incident)
        with self._lock:
            hit = self._prepared.get(key) or self._items.get(key)
            if hit is None:
                return None
            if key in self._items:
                self._items.move_to_end(key)
            return hit.model_copy(update={"cached": True})

    def put(self, verdict: Verdict) -> None:
        with self._lock:
            key = AnswerCache.key(verdict.incident)
            self._items[key] = verdict
            self._items.move_to_end(key)
            while len(self._items) > self.size:
                self._items.popitem(last=False)

    def forget(self, incident: str) -> None:
        with self._lock:
            self._items.pop(AnswerCache.key(incident), None)
