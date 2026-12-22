"""Command line: opsagent serve | run | ask | audit."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import uuid
from pathlib import Path

import yaml

from opsagent.browser import Browser
from opsagent.channels import Nobody, Scripted, Terminal
from opsagent.engine import PLAYBOOK_DIR, Agent, load_playbook
from opsagent.memory import Memory


def _home() -> Path:
    return Path(os.environ.get("OPSAGENT_HOME", ".opsagent"))


def _credentials(demo: bool) -> dict[str, str]:
    from opsagent.portals.spec import CREDENTIALS

    if demo:
        return CREDENTIALS
    try:
        return {"username": os.environ["OPSAGENT_USERNAME"], "password": os.environ["OPSAGENT_PASSWORD"]}
    except KeyError as missing:
        raise SystemExit(f"Set {missing.args[0]} for the portal given with --url") from None


def serve(a) -> None:
    import uvicorn

    from opsagent.console_api import console_app

    password = os.environ.get("OPSAGENT_CONSOLE_PASSWORD")
    if a.host not in ("127.0.0.1", "localhost") and not password:
        raise SystemExit("Set OPSAGENT_CONSOLE_PASSWORD before you open the console to other machines")
    print(f"Operator console: http://localhost:{a.port}")
    uvicorn.run(console_app(f"http://127.0.0.1:{a.port}", password=password), host=a.host, port=a.port, log_level="warning")


def run(a) -> None:
    from opsagent.portals.app import create_instance
    from opsagent.portals.layouts import named_layouts
    from opsagent.portals.spec import PORTALS
    from opsagent.server import LocalServer

    book = yaml.safe_load(Path(a.playbook).read_text(encoding="utf-8")) if a.playbook else load_playbook(a.workflow)
    given = dict(pair.split("=", 1) for pair in a.set)
    jobs = [{**given, **row} for row in csv.DictReader(open(a.csv, encoding="utf-8-sig"))] if a.csv else [given]
    channel = Scripted(lambda r: {"approved": True, "by": "--yes"} if r["kind"] == "approve" else None) if a.yes else Terminal() if sys.stdin.isatty() else Nobody()
    memory, server, url = Memory(_home() / "memory.db"), None, a.url
    if not url:
        server = LocalServer().__enter__()
        inst = create_instance(book["portal"], named_layouts(PORTALS[book["portal"]])[a.layout])
        url = f"{server.url}/p/{inst.id}/"
    failed = 0
    for inputs in jobs:
        run_id = uuid.uuid4().hex[:10]
        browser = Browser(url, tuple(a.allow_host), headless=not a.show)
        agent = Agent(browser, memory, channel, credentials=_credentials(not a.url), pictures=_home() / "runs" / run_id,
                      resolver=_resolver(a.claude), on_event=lambda e: print(f"{e['t']:6.1f}s  {e['kind']:<10} {e['text']}"))
        result = agent.run(book, inputs, run_id)
        browser.close()
        failed += result.status not in ("done", "already_done")
        print(f"\n{result.status.upper()}: {result.message}  ({result.seconds} s, {result.questions} questions)")
        if result.rows:
            out = csv.DictWriter(open(a.out, "w", newline="", encoding="utf-8") if a.out else sys.stdout, fieldnames=list(result.rows[0]))
            out.writeheader()
            out.writerows(result.rows)
    if server:
        server.__exit__()
    raise SystemExit(1 if failed else 0)


def _resolver(wanted: bool):
    if not wanted:
        return None
    from opsagent.llm import ClaudeResolver

    return ClaudeResolver()


def ask(a) -> None:
    from opsagent.llm import plan_task

    plan = plan_task(a.task)
    if not plan["workflow"]:
        raise SystemExit("No playbook fits this task")
    print(json.dumps(plan, indent=2, ensure_ascii=False))
    if plan["missing"]:
        raise SystemExit("The task does not say: " + ", ".join(plan["missing"]))
    a.workflow, a.playbook, a.csv, a.set = plan["workflow"], None, None, [f"{k}={v}" for k, v in plan["inputs"].items()]
    run(a)


def audit(a) -> None:
    memory = Memory(_home() / "memory.db")
    for row in reversed(memory.audit_rows(a.last)):
        print(f"{row['seq']:>5} {row['at']} {row['run']} {row['event']:<10} {row['data'].get('text', '')}")
    broken = memory.verify_audit()
    print("Audit trail intact" if broken is None else f"Audit trail broken at row {broken}")
    raise SystemExit(0 if broken is None else 1)


def main() -> None:
    p = argparse.ArgumentParser(prog="opsagent", description="Back-office work in web portals, with a person in control")
    sub = p.add_subparsers(required=True)
    s = sub.add_parser("serve", help="start the operator console and the demo portals")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8800)
    s.set_defaults(func=serve)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--layout", default="v1", choices=["v1", "v2", "v3", "v4", "tampered"], help="demo portal version")
    common.add_argument("--url", help="a real portal instead of the demo one")
    common.add_argument("--allow-host", action="append", default=[], help="extra host the page may load from")
    common.add_argument("--yes", action="store_true", help="approve automatically (policy limits still apply)")
    common.add_argument("--claude", action="store_true", help="let Claude match unknown wording before a person is asked")
    common.add_argument("--show", action="store_true", help="show the browser window")
    common.add_argument("--out", help="write collected rows to this CSV file")
    r = sub.add_parser("run", parents=[common], help="run one playbook")
    r.add_argument("workflow", nargs="?", default="enter_vendor_bill", choices=[x.stem for x in sorted(PLAYBOOK_DIR.glob("*.yaml"))])
    r.add_argument("--playbook", help="path to your own playbook file")
    r.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
    r.add_argument("--csv", help="one run per row, column names are input names")
    r.set_defaults(func=run)
    k = sub.add_parser("ask", parents=[common], help="describe the task in a sentence (needs Claude)")
    k.add_argument("task")
    k.set_defaults(func=ask)
    t = sub.add_parser("audit", help="print and verify the audit trail")
    t.add_argument("--last", type=int, default=50)
    t.set_defaults(func=audit)
    a = p.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
