"""Serves the mock portals. The operator console is added in console_api.py."""

from __future__ import annotations

import socket
import threading
import time

import uvicorn
from fastapi import FastAPI

from opsagent.portals.app import router


def portal_app() -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(router)
    return app


class LocalServer:
    """Runs an app on a free local port in a background thread (tests, evaluation, command line)."""

    def __init__(self, app: FastAPI | None = None, port: int = 0):
        if not port:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
        self.port = port
        self.server = uvicorn.Server(uvicorn.Config(app or portal_app(), host="127.0.0.1", port=port, log_level="error"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> LocalServer:
        self.thread.start()
        while not self.server.started:
            time.sleep(0.02)
        return self

    def __exit__(self, *exc) -> None:
        self.server.should_exit = True
        self.thread.join(5)
