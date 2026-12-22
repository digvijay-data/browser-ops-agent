"""Thin layer over Playwright: look at the page, act on one element, take pictures. No decisions are made here."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

from opsagent.guard import NetworkGate

SNAPSHOT = Path(__file__).with_name("snapshot.js").read_text(encoding="utf-8")
FORM_PAYLOAD = """ref => { const f = document.querySelector(`form[data-ops-ref="${ref}"]`); if (!f) return null;
  return { path: new URL(f.action).pathname, entries: [...new FormData(f).entries()].map(([k, v]) => [k, String(v)]) } }"""
MARK = """items => { document.querySelectorAll('.__ops').forEach(e => e.remove()); for (const [ref, colour, text] of items) {
  const e = document.querySelector(`[data-ops-ref="${ref}"]`); if (!e) continue; const r = (e.type === 'radio' && e.closest('fieldset') || e).getBoundingClientRect(); if (!r.width) continue;
  const d = document.createElement('div'); d.className = '__ops';
  d.style.cssText = `position:absolute;z-index:99;pointer-events:none;border:2px solid ${colour};border-radius:5px;left:${r.x + scrollX - 3}px;top:${r.y + scrollY - 3}px;width:${r.width + 6}px;height:${r.height + 6}px`;
  if (text) { const t = document.createElement('span'); t.textContent = text; t.style.cssText = `position:absolute;right:0;top:-17px;background:${colour};color:#fff;font:600 11px/15px system-ui;padding:1px 6px;border-radius:3px;white-space:nowrap`; d.append(t); }
  document.body.append(d); } }"""


class Browser:
    def __init__(self, base_url: str, extra_hosts: tuple[str, ...] = (), headless: bool = True, playwright_browser=None):
        self.gate = NetworkGate({urlsplit(base_url).netloc, *extra_hosts})
        self.base_url = base_url
        self._pw = None
        if playwright_browser is None:
            self._pw = sync_playwright().start()
            playwright_browser = launch(self._pw, headless)
        self._browser = playwright_browser
        self._context = playwright_browser.new_context(viewport={"width": 1200, "height": 820}, service_workers="block",
                                                       accept_downloads=False)
        self._context.route("**/*", self.gate.handle)
        self._context.route_web_socket("**/*", lambda ws: ws.close())
        self.page: Page = self._context.new_page()
        self.page.set_default_timeout(5000)

    def close(self) -> None:
        self._context.close()
        if self._pw:
            self._browser.close()
            self._pw.stop()

    def open(self, url: str) -> None:
        self.page.goto(url, wait_until="domcontentloaded")

    def look(self, until: Callable[[dict], bool] | None = None, timeout: float = 4.0) -> dict:
        """Snapshot once the page has settled (two equal looks in a row) and `until` holds, or the time is up."""
        deadline, last = time.monotonic() + timeout, None
        while True:
            try:
                snap = self.page.evaluate(SNAPSHOT)
            except PlaywrightError:  # navigating right now
                snap = None
            if snap:
                shape = (snap["url"], len(snap["buttons"]), len(snap["records"]), sum(f["visible"] for f in snap["fields"]), len(snap["text"]))
                if (shape == last and (until is None or until(snap))) or time.monotonic() > deadline:
                    return snap
                last = shape
            elif time.monotonic() > deadline + 4:
                raise TimeoutError("the page did not load")
            self.page.wait_for_timeout(40)

    def _loc(self, ref: str):
        return self.page.locator(f'[data-ops-ref="{ref}"]')

    def click(self, ref: str) -> None:
        self._loc(ref).click(no_wait_after=True)

    def set_value(self, el: dict, value: str) -> None:
        loc = self._loc(el["ref"])
        if el["type"] == "select":
            loc.select_option(label=next(o for o in el["options"] if o.casefold() == value.casefold()))
        elif el["type"] == "radio":
            self.page.locator(el["selector"]).nth([o.casefold() for o in el["options"]].index(value.casefold())).check()
        elif el["type"] == "combobox":
            loc.click()
            want = [o.casefold() for o in el["options"]].index(value.casefold())
            loc.locator("xpath=..").get_by_role("option").nth(want).click()
        else:
            loc.fill(value)

    def form_payload(self, form_ref: str) -> tuple[str, dict[str, str]]:
        found = self.page.evaluate(FORM_PAYLOAD, form_ref)
        if not found:
            raise RuntimeError("the form is no longer on the page")
        return found["path"], dict(found["entries"])

    def picture(self, path: Path, marks: list[tuple[str, str, str]] = ()) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if marks:
            self.page.evaluate(MARK, [list(m) for m in marks])
        self.page.screenshot(path=str(path), type="jpeg", quality=70, full_page=True)
        if marks:
            self.page.evaluate(MARK, [])


def launch(pw, headless: bool = True):
    """OPSAGENT_CHROMIUM points to an existing Chromium or Chrome when Playwright's own download is not available."""
    return pw.chromium.launch(headless=headless, executable_path=os.environ.get("OPSAGENT_CHROMIUM") or None)
