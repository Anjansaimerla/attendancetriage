"""Async stdio MCP client bridge with explicit startup and teardown."""

from __future__ import annotations

import json
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any, Optional

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

MCP_SERVER_PATH = Path(__file__).resolve().parent / "mcp_server.py"


class MCPToolBridge:
    """Manages a stdio connection to the local attendance MCP server."""

    def __init__(self, server_path: Path = MCP_SERVER_PATH) -> None:
        self.server_path = server_path
        self._stack: Optional[AsyncExitStack] = None
        self._session: Optional[ClientSession] = None

    async def startup(self) -> None:
        """Spawn the MCP server subprocess and initialize the ClientSession."""
        if self._session is not None:
            return
        stack = AsyncExitStack()
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(self.server_path)],
            env=dict(os.environ),
        )
        read, write = await stack.enter_async_context(stdio_client(params))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        self._stack = stack
        self._session = session

    async def shutdown(self) -> None:
        """Cleanly close the ClientSession and terminate the stdio subprocess."""
        if self._stack is not None:
            try:
                await self._stack.aclose()
            finally:
                self._stack = None
                self._session = None

    @property
    def is_connected(self) -> bool:
        return self._session is not None

    async def list_tools(self) -> list[str]:
        if self._session is None:
            await self.startup()
        assert self._session is not None
        res = await self._session.list_tools()
        return [t.name for t in res.tools]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Invoke an MCP tool and parse its JSON text payload."""
        if self._session is None:
            await self.startup()
        assert self._session is not None
        result = await self._session.call_tool(name, arguments)
        if not result.content:
            return {}
        text = getattr(result.content[0], "text", "")
        return json.loads(text) if text else {}

    async def __aenter__(self) -> "MCPToolBridge":
        await self.startup()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.shutdown()
