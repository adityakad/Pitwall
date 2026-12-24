"""Per-request tracing: Langfuse spans when it is configured, span timings for the log always.

`Tracer.trace()` opens one trace per request; `span()` opens a child anywhere below it (the
retrievers, the generator call) without passing a tracer around, via a context variable.
With no active trace, or no Langfuse keys, spans only time themselves. Tracing never fails a
request: a Langfuse error is logged and the request carries on untraced.
"""

import logging
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("pitwall.tracing")


class Observation:
    """What `span()` yields: `update()` forwards to Langfuse when tracing is on."""

    def __init__(self, inner: Any = None) -> None:
        self._inner = inner

    def update(self, **fields: Any) -> None:
        if self._inner is None:
            return
        try:
            self._inner.update(**fields)
        except Exception:
            logger.warning("langfuse update failed", exc_info=True)


@dataclass
class RequestTrace:
    trace_id: str | None = None
    timings_ms: dict[str, float] = field(default_factory=dict)
    root: Observation = field(default_factory=Observation)
    client: Any = None

    def update(self, **fields: Any) -> None:
        self.root.update(**fields)

    def label(self, name: str, value: str) -> None:
        """A value to filter and count traces by in Langfuse (a categorical score)."""
        if self.client is None:
            return
        try:
            self.client.score_current_trace(name=name, value=value, data_type="CATEGORICAL")
        except Exception:
            logger.warning("langfuse score failed", exc_info=True)


_current: ContextVar[RequestTrace | None] = ContextVar("pitwall_trace", default=None)


def _elapsed_ms(start: float) -> float:
    return (time.perf_counter() - start) * 1000


def _open(stack: ExitStack, client: Any, **kwargs: Any) -> Observation:
    try:
        return Observation(stack.enter_context(client.start_as_current_observation(**kwargs)))
    except Exception:
        logger.warning("langfuse span %r failed to start", kwargs.get("name"), exc_info=True)
        return Observation()


@contextmanager
def span(name: str, *, as_type: str = "span", **fields: Any) -> Iterator[Observation]:
    """Child span of the active trace. Its duration is added to `timings_ms[name]`."""
    req = _current.get()
    start = time.perf_counter()
    stack = ExitStack()
    obs = Observation()
    if req is not None and req.client is not None:
        obs = _open(stack, req.client, name=name, as_type=as_type, **fields)
    try:
        with stack:
            yield obs
    finally:
        if req is not None:
            req.timings_ms[name] = req.timings_ms.get(name, 0.0) + _elapsed_ms(start)


class Tracer:
    def __init__(self, client: Any = None) -> None:
        """`client`: a `langfuse.Langfuse`, or None to only time spans."""
        self.client = client

    @property
    def enabled(self) -> bool:
        return self.client is not None

    @contextmanager
    def trace(
        self,
        name: str,
        *,
        input: Any = None,
        metadata: dict[str, Any] | None = None,
        tags: list[str] | None = None,
    ) -> Iterator[RequestTrace]:
        req = RequestTrace(client=self.client)
        token = _current.set(req)
        start = time.perf_counter()
        stack = ExitStack()
        if self.client is not None:
            try:
                if tags:
                    from langfuse import propagate_attributes

                    stack.enter_context(propagate_attributes(tags=tags))
                req.root = _open(stack, self.client, name=name, input=input, metadata=metadata)
                req.trace_id = self.client.get_current_trace_id()
            except Exception:
                logger.warning("langfuse trace failed to start", exc_info=True)
        try:
            with stack:
                yield req
        finally:
            req.timings_ms[name] = _elapsed_ms(start)
            _current.reset(token)

    def file(self, name: str, seed: str, content: dict[str, Any]) -> str | None:
        """A trace for something that has none, to hang a score on. The same seed gives the same
        trace. Returns its id, or None without Langfuse."""
        if self.client is None:
            return None
        try:
            trace_id = self.client.create_trace_id(seed=seed)
            with self.client.start_as_current_observation(
                name=name,
                trace_context={"trace_id": trace_id},
                input=content.get("question"),
                output=content,
            ):
                return trace_id
        except Exception:
            logger.warning("langfuse trace failed", exc_info=True)
            return None

    def rate(self, trace_id: str, *, name: str, right: bool, score_id: str, **fields: Any) -> bool:
        """A yes or no about a finished trace. The same score id replaces the earlier verdict."""
        if self.client is None:
            return False
        try:
            self.client.create_score(
                trace_id=trace_id,
                name=name,
                value=int(right),
                data_type="BOOLEAN",
                score_id=score_id,
                **fields,
            )
            return True
        except Exception:
            logger.warning("langfuse score failed", exc_info=True)
            return False

    def shutdown(self) -> None:
        """Send buffered spans; call once when the process stops."""
        if self.client is not None:
            try:
                self.client.shutdown()
            except Exception:
                logger.warning("langfuse shutdown failed", exc_info=True)


def make_tracer(settings) -> Tracer:
    """Langfuse when both keys are set (empty values count as unset), timings only otherwise."""
    public = settings.langfuse_public_key and settings.langfuse_public_key.get_secret_value()
    secret = settings.langfuse_secret_key and settings.langfuse_secret_key.get_secret_value()
    if not (public and secret):
        return Tracer()
    from langfuse import Langfuse

    from pitwall import __version__

    client = Langfuse(
        public_key=public,
        secret_key=secret,
        host=settings.langfuse_host,
        environment=settings.langfuse_environment,
        release=__version__,
    )
    return Tracer(client)
