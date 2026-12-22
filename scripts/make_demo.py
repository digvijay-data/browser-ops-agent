"""Records real runs through the console and writes the screenshots, the GIF and the static replay in docs/.

    python scripts/make_demo.py
"""

from __future__ import annotations

import json
import shutil
import socket
import tempfile
from io import BytesIO
from pathlib import Path

import httpx
from PIL import Image
from playwright.sync_api import sync_playwright

from opsagent.browser import launch
from opsagent.console_api import console_app
from opsagent.server import LocalServer

ROOT = Path(__file__).resolve().parent.parent
SHOTS, DEMO = ROOT / "docs" / "screenshots", ROOT / "docs"


def drive(client, page, workflow, layout, shots=None, frames=None):
    """Run one task in the console window, answer like an operator, return the recorded state."""
    shots = shots or {}
    names = client.get("/api/catalog").json()
    page.click("[data-tab=run]")
    page.click(f"#tasks button:text-is('{next(w['title'] for w in names['workflows'] if w['id'] == workflow)}')")
    portal = next(w["portal"] for w in names["workflows"] if w["id"] == workflow)
    page.click(f"#vers button:text-is('{next(x['title'] for x in names['layouts'][portal] if x['id'] == layout)}')")

    def frame(ms):
        if frames is not None:
            frames.append((page.screenshot(type="jpeg", quality=90), ms))

    frame(1200)
    with page.expect_response(lambda r: r.url.endswith("/api/runs") and r.request.method == "POST") as started:
        page.click("#start")
    run = started.value.json()["id"]
    answered = 0
    while True:
        page.wait_for_timeout(250)
        frame(260)
        state = client.get(f"/api/runs/{run}").json()
        if state["result"]:
            break
        if state["pending"] and state["pending"]["id"] != answered:
            answered = state["pending"]["id"]
            page.wait_for_selector("#ask .card")
            page.wait_for_timeout(500)
            kind = state["pending"]["kind"]
            frame(2600)
            if kind in shots:
                page.screenshot(path=str(SHOTS / shots[kind]))
            page.click("#ask .primary")
    page.wait_for_selector("#result .done")
    page.wait_for_timeout(400)
    frame(2600)
    if "result" in shots:
        page.screenshot(path=str(SHOTS / shots["result"]))
    return run, state


def export(client, run, state, home):
    name = f"{state['workflow']}-{state['layout']}"
    folder = DEMO / "data" / name
    folder.mkdir(parents=True, exist_ok=True)
    for event in state["events"]:
        if event.get("picture"):
            img = Image.open(home / "runs" / run / event["picture"])
            img.thumbnail((1000, 2000))
            img.save(folder / event["picture"], quality=60)
    (DEMO / "data" / f"{name}.json").write_text(json.dumps({"events": state["events"], "result": state["result"]}, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(DEMO / "data", ignore_errors=True)
    home = Path(tempfile.mkdtemp())
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with LocalServer(console_app(f"http://127.0.0.1:{port}", home), port) as server, sync_playwright() as pw, httpx.Client(base_url=server.url) as client:
        browser = launch(pw)
        page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        page.goto(server.url)
        page.wait_for_selector("#tasks button")
        catalog = client.get("/api/catalog").json()
        shots = {
            ("pay_vendor", "v3"): {"approve": "01_approval.png", "result": "02_done.png"},
            ("enter_vendor_bill", "v4"): {"value": "03_new_mandatory_field.png", "result": "04_server_error_no_duplicate.png"},
            ("pay_vendor", "tampered"): {"result": "05_tampered_form_blocked.png"},
            ("collect_delayed_shipments", "v3"): {"result": "06_collected_rows.png"},
        }
        for workflow in catalog["workflows"]:
            for layout in catalog["layouts"][workflow["portal"]]:
                if layout["id"] == "tampered" and not workflow["writes"]:
                    continue
                run, state = drive(client, page, workflow["id"], layout["id"], shots.get((workflow["id"], layout["id"])))
                print(workflow["id"], layout["id"], state["result"]["status"], state["result"]["message"])
                export(client, run, state, home)
        for tab, name in (("eval", "07_test_results.png"), ("audit", "08_audit_trail.png")):
            page.click(f"[data-tab={tab}]")
            page.wait_for_timeout(500)
            page.screenshot(path=str(SHOTS / name))
        (DEMO / "data" / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
        (DEMO / "data" / "evaluation.json").write_text(json.dumps(client.get("/api/evaluation").json(), ensure_ascii=False), encoding="utf-8")
        (DEMO / "data" / "audit.json").write_text(json.dumps(client.get("/api/audit").json(), ensure_ascii=False), encoding="utf-8")
        html = (ROOT / "opsagent" / "console" / "index.html").read_text(encoding="utf-8")
        (DEMO / "index.html").write_text(html.replace("<script>\nconst REPLAY", "<script>window.OPS_REPLAY = true</script>\n<script>\nconst REPLAY"), encoding="utf-8")
        (DEMO / ".nojekyll").touch()

        small = browser.new_page(viewport={"width": 1280, "height": 800})
        small.goto(server.url)
        small.wait_for_selector("#tasks button")
        frames: list = []
        for workflow, layout in (("enter_vendor_bill", "v3"), ("pay_vendor", "tampered")):
            drive(client, small, workflow, layout, frames=frames)
        browser.close()
    images = [Image.open(BytesIO(raw)).convert("RGB").resize((1000, 625), Image.LANCZOS) for raw, _ in frames]
    sheet = Image.new("RGB", (1000, 625 * 6))  # one palette from six frames, so no colour is lost
    for i in range(6):
        sheet.paste(images[(len(images) - 1) * i // 5], (0, 625 * i))
    palette = sheet.quantize(255, method=Image.Quantize.FASTOCTREE)
    images = [i.quantize(palette=palette, dither=Image.Dither.NONE) for i in images]
    images[0].save(SHOTS / "demo.gif", save_all=True, append_images=images[1:], duration=[ms for _, ms in frames], loop=0)


if __name__ == "__main__":
    main()
