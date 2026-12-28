"""`/mcp`: the address where other AI assistants reach the rules (see pitwall.mcp_server).

The server behind it is loaded by the first call to it. Its library takes an eighth of the time that
the app needs to start, and on a host that sleeps, a visitor of the web page waits for that.
"""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import anyio
from anyio.abc import TaskGroup, TaskStatus
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse, RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send

if TYPE_CHECKING:
    from mcp.server import MCPServer

logger = logging.getLogger("pitwall.assistants")

# What a browser must be allowed to send, for the web app's own page about this.
MCP_HEADERS = ("Accept", "MCP-Protocol-Version", "Mcp-Method", "Mcp-Name")


class Assistants:
    """An endpoint that starts its server at the first call. A website may only call it from its
    visitors' browsers if the API trusts that site; assistants aren't websites and name no origin.
    Someone who opens the address in a browser gets the page that explains it.

    `load` makes the server; it runs in a thread, as it may import the library."""

    def __init__(
        self, load: "Callable[[], MCPServer]", trusted: Callable[[str], bool], page: str | None
    ) -> None:
        self._load, self._trusted, self._page = load, trusted, page
        self._app: ASGIApp | None = None
        self._tasks: TaskGroup | None = None
        self._one_at_a_time = anyio.Lock()

    @asynccontextmanager
    async def run(self) -> AsyncIterator[None]:
        """For as long as the API runs."""
        async with anyio.create_task_group() as self._tasks:
            yield
            self._tasks.cancel_scope.cancel()
        self._tasks = self._app = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if origin and not self._trusted(origin):
            await PlainTextResponse("This website may not call PitWall.", 403)(scope, receive, send)
        elif self._page and scope["method"] == "GET" and "text/html" in headers.get("accept", ""):
            await RedirectResponse(self._page)(scope, receive, send)
        else:
            app = self._app or await self._start()
            await app(scope, receive, send)

    async def _start(self) -> ASGIApp:
        async with self._one_at_a_time:
            if self._app is None:
                assert self._tasks is not None, "run() has to be open"
                self._app = await self._tasks.start(self._serve)
        return self._app

    async def _serve(self, *, task_status: TaskStatus[ASGIApp]) -> None:
        server = await run_in_threadpool(self._load)
        # Each request stands alone, as the free host may stop between two of them. The host name
        # isn't checked: that protects private servers, and these rules are public.
        from mcp.server.transport_security import TransportSecuritySettings

        [route] = server.streamable_http_app(
            json_response=True,
            stateless_http=True,
            max_request_body_size=64 * 1024,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        ).routes
        async with server.session_manager.run():
            logger.info("assistants can call now")
            task_status.started(route.app)
            await anyio.sleep_forever()
