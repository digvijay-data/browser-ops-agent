"""Operator console: start runs, watch them, answer questions and approve submissions."""

from __future__ import annotations

import base64
import json
import os
import secrets
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from opsagent.browser import Browser
from opsagent.channels import Waiting
from opsagent.engine import Agent, load_playbook, playbooks
from opsagent.memory import Memory
from opsagent.portals.app import create_instance, router
from opsagent.portals.layouts import named_layouts
from opsagent.portals.spec import CREDENTIALS, PORTALS

HERE = Path(__file__).parent
LAYOUT_TITLES = {"v1": "Original", "v2": "New ids", "v3": "Redesign", "v4": "Hostile", "tampered": "Tampered"}


class NewRun(BaseModel):
    workflow: str
    layout: str = "v1"
    inputs: dict[str, str] = {}


class Answer(BaseModel):
    request: int
    answer: dict | None = None


class LiveRun:
    def __init__(self, body: NewRun, base: str, home: Path, memory: Memory, slots: threading.Semaphore):
        book = load_playbook(body.workflow)
        self.id, self.workflow, self.title, self.layout = uuid.uuid4().hex[:10], book["id"], book["title"], body.layout
        self.portal = book["portal"]
        self.events: list[dict] = []
        self.result: dict | None = None
        self.pending: dict | None = None
        self.pending_id = 0
        self.pictures = home / "runs" / self.id
        self.channel = Waiting(self._pending)
        self.inputs = {k: v for k, v in body.inputs.items() if k in book["inputs"]}
        instance = create_instance(self.portal, named_layouts(PORTALS[self.portal])[body.layout], instance_id=f"{self.portal}-{self.id}")
        self.url = f"{base}/p/{instance.id}/"
        self.memory, self.slots = memory, slots
        threading.Thread(target=self._work, daemon=True).start()

    def _pending(self, request: dict | None) -> None:
        if request:
            self.pending_id += 1
        self.pending = {**request, "id": self.pending_id} if request else None

    def _work(self) -> None:
        with self.slots:
            browser = None
            try:
                browser = Browser(self.url)
                agent = Agent(browser, self.memory, self.channel, credentials=CREDENTIALS, on_event=self.events.append, pictures=self.pictures)
                result = agent.run(self.workflow, self.inputs, self.id).as_dict()
                result.pop("events")
                self.result = result
            except Exception as exc:
                self.result = {"status": "failed", "message": f"{type(exc).__name__}: could not start the browser", "reference": ""}
            finally:
                if browser:
                    browser.close()

    def state(self) -> dict:
        return {"id": self.id, "workflow": self.workflow, "title": self.title, "layout": self.layout, "portal": self.portal,
                "events": list(self.events), "pending": self.pending, "result": self.result}


def catalog() -> dict:
    return {
        "workflows": [{k: b[k] for k in ("id", "title", "summary", "portal", "inputs")} | {"writes": bool(b.get("key"))} for b in playbooks()],
        "layouts": {p.key: [{"id": n, "title": LAYOUT_TITLES[n], "changes": x.summary()} for n, x in named_layouts(p).items()] for p in PORTALS.values()},
    }


def console_app(base_url: str, home: Path | None = None, password: str | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    home = home or Path(os.environ.get("OPSAGENT_HOME", ".opsagent"))
    memory, runs, slots = Memory(home / "memory.db"), {}, threading.Semaphore(2)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.url.path.startswith("/p/"):  # the portals have their own sign-in
            return await call_next(request)
        if password:
            header = request.headers.get("authorization", "")
            try:
                given = base64.b64decode(header.removeprefix("Basic ")).decode().split(":", 1)[1] if header.startswith("Basic ") else ""
            except (ValueError, IndexError):
                given = ""
            if not secrets.compare_digest(given.encode(), password.encode()):
                return Response("Sign in", 401, {"WWW-Authenticate": 'Basic realm="Operator console"'})
        # Approvals must come from this console, not from a form on another site or from a portal page.
        if request.method == "POST" and request.headers.get("x-opsagent") != "console":
            return JSONResponse({"detail": "missing console header"}, 403)
        return await call_next(request)

    def find(run_id: str) -> LiveRun:
        if run_id not in runs:
            raise HTTPException(404, "unknown run")
        return runs[run_id]

    @app.get("/")
    def index():
        return FileResponse(HERE / "console" / "index.html")

    @app.get("/api/catalog")
    def get_catalog():
        return catalog()

    @app.get("/api/evaluation")
    def evaluation():
        folder = HERE.parent / "eval"
        return {n: json.loads((folder / f"{n}.json").read_text(encoding="utf-8")) for n in ("dev", "heldout") if (folder / f"{n}.json").exists()}

    @app.post("/api/runs")
    def start(body: NewRun):
        if body.workflow not in {b["id"] for b in playbooks()} or body.layout not in LAYOUT_TITLES:
            raise HTTPException(422, "unknown workflow or layout")
        run = LiveRun(body, base_url, home, memory, slots)
        runs[run.id] = run
        return {"id": run.id}

    @app.get("/api/runs/{run_id}")
    def state(run_id: str):
        return find(run_id).state()

    @app.post("/api/runs/{run_id}/answer")
    def answer(run_id: str, body: Answer):
        run = find(run_id)
        if not run.pending or run.pending["id"] != body.request:
            raise HTTPException(409, "this question is no longer open")
        reply = {**body.answer, "by": "console operator"} if body.answer else None
        run.channel.reply(reply)
        return {"ok": True}

    @app.get("/api/runs/{run_id}/pictures/{name}")
    def picture(run_id: str, name: str):
        path = find(run_id).pictures / Path(name).name
        if not path.is_file():
            raise HTTPException(404, "no such picture")
        return FileResponse(path)

    @app.get("/api/audit")
    def audit():
        return {"broken_at": memory.verify_audit(), "rows": memory.audit_rows(100)}

    app.include_router(router)
    return app
