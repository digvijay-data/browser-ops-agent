"""Controls that hold even if the rest of the agent is wrong.

* Policy decides allow, ask or deny before anything is submitted.
* An approval is tied to a fingerprint of the exact form contents that were shown to the person.
* The network gate stops every write request that has no matching permit, and every request to an unknown host.
  It works on the request itself, so a misread button, a script on the page or a misled model cannot get around it.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import yaml

from opsagent.normalize import parse_money


class Policy:
    def __init__(self, path: str | Path | None = None):
        self.config = yaml.safe_load(Path(path or Path(__file__).with_name("policy.yaml")).read_text(encoding="utf-8"))

    def decide(self, workflow: str, amount: float | None, untouched: bool) -> tuple[str, str]:
        for rule in self.config.get("rules", []):
            if rule.get("workflow") not in (None, workflow):
                continue
            if "amount_above" in rule and not (amount is not None and amount > rule["amount_above"]):
                continue
            if "amount_up_to" in rule and not (amount is not None and amount <= rule["amount_up_to"]):
                continue
            if rule.get("only_if_untouched") and not untouched:
                continue
            return rule["decision"], rule["name"]
        return self.config.get("default", "ask"), "A person approves every submission unless a policy rule says otherwise"


def fingerprint(url: str, payload: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps([urlsplit(url).path, sorted(payload.items())], ensure_ascii=False).encode()).hexdigest()[:16]


@dataclass
class Permit:
    """Lets exactly one write request through, and only with the approved contents."""

    purpose: str
    path: str
    payload: dict[str, str]
    used: bool = False


@dataclass
class NetworkGate:
    allowed_hosts: set[str]
    permit: Permit | None = None
    blocked: list[dict] = field(default_factory=list)
    sent: list[str] = field(default_factory=list)

    def check(self, method: str, url: str, body: str | None, content_type: str = "") -> str | None:
        """Return the reason to block, or None to let the request through."""
        parts = urlsplit(url)
        if parts.scheme in ("data", "blob", "about"):
            return None
        if parts.netloc not in self.allowed_hosts:
            return f"host {parts.netloc} is not on the allow-list"
        if method.upper() in ("GET", "HEAD", "OPTIONS"):
            return None
        if self.permit is None or self.permit.used:
            return "write request without an approval"
        if parts.path != self.permit.path:
            return "write request to a different address than the one approved"
        actual = self._decode(body, content_type)
        if actual is None:
            return "write request with contents that cannot be checked"
        if actual != self.permit.payload:
            changed = sorted(k for k in actual.keys() | self.permit.payload.keys() if actual.get(k) != self.permit.payload.get(k))
            return "contents differ from what was approved: " + ", ".join(changed)
        self.permit.used = True
        self.sent.append(self.permit.purpose)
        return None

    @staticmethod
    def _decode(body: str | None, content_type: str) -> dict[str, str] | None:
        try:
            if "json" in content_type:
                data = json.loads(body or "{}")
                return {k: str(v) for k, v in data.items()} if isinstance(data, dict) else None
            if "multipart" in content_type:
                return None
            pairs = parse_qsl(body or "", keep_blank_values=True)
        except ValueError:
            return None
        return dict(pairs) if len({k for k, _ in pairs}) == len(pairs) else None

    def handle(self, route) -> None:
        """Playwright route handler."""
        request = route.request
        reason = self.check(request.method, request.url, request.post_data, request.headers.get("content-type", ""))
        if reason:
            self.blocked.append({"method": request.method, "url": request.url.split("?")[0], "reason": reason})
            if request.is_navigation_request() and request.method != "GET":
                route.fulfill(status=204)  # nothing is sent and the page stays open, so the person can see what it tried
            else:
                route.abort("blockedbyclient")
        else:
            route.continue_()


def amount_in(values: dict[str, str], concept: str | None) -> float | None:
    return parse_money(values[concept]) if concept and values.get(concept) else None
