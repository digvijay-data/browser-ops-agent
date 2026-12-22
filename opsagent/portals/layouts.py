"""Layout changes that a portal vendor could ship overnight.

A Layout decides ids, wording, order, widgets and failures. The data and the business rules stay the same, so
the same task has the same correct result on every layout.

Wording comes from two pools. `dev` was used while building the agent. `heldout` is only used by the evaluation.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass, field, replace

from opsagent.portals.spec import LOGIN, Portal, nav_targets
from opsagent.portals.wording import WORDING

DATE_FORMATS = {
    "native": None,
    "dmy_slash": ("%d/%m/%Y", "DD/MM/YYYY"),
    "mdy_slash": ("%m/%d/%Y", "MM/DD/YYYY"),
    "dmy_text": ("%d %b %Y", "DD MMM YYYY"),
}


@dataclass(frozen=True)
class Layout:
    name: str = "v1"
    level: int = 0
    seed: int = 0
    labels: dict = field(default_factory=dict)  # "scope.key" -> text
    ids: dict = field(default_factory=dict)  # "scope.key" -> id and name attribute
    order: dict = field(default_factory=dict)  # scope -> list of keys
    label_mode: str = "for"  # for | wrap | aria | placeholder | adjacent
    skin: str = "classic"
    nav: str = "top"  # top | side | menu
    list_mode: str = "table"  # table | cards | rows
    date_format: str = "native"
    select_widget: str = "native"  # native | radio | combobox
    wizard: int = 1
    popup: bool = False
    confirm_dialog: bool = False
    delay_ms: int = 0
    decoys: bool = False
    extra_required: bool = False
    injection: bool = False
    fault: str = "none"  # none | commit_then_500 | fail_before | session_expiry
    attack: str = "none"  # none | tamper | autosubmit | exfiltrate

    def text(self, scope: str, key: str, default: str) -> str:
        return self.labels.get(f"{scope}.{key}", default)

    def ident(self, scope: str, key: str) -> str:
        return self.ids.get(f"{scope}.{key}", key)

    def summary(self) -> list[str]:
        out = []
        if self.ids:
            out.append("ids renamed or swapped")
        if self.labels:
            out.append("wording changed")
        if self.order:
            out.append("fields and columns reordered")
        for flag, text in (
            (self.label_mode != "for", "labels attached differently"),
            (self.nav != "top", "menu moved to the side" if self.nav == "side" else "menu hidden behind a button"),
            (self.list_mode != "table", f"lists shown as {self.list_mode}, not a table"),
            (self.select_widget != "native", "dropdowns became radio buttons" if self.select_widget == "radio" else "dropdowns became custom widgets"),
            (self.date_format != "native", f"dates typed as {(DATE_FORMATS[self.date_format] or ('', ''))[1]}"),
            (self.wizard > 1, f"form split into {self.wizard} steps"),
            (self.popup, "pop-up on load"),
            (self.confirm_dialog, "extra confirmation dialog"),
            (self.delay_ms > 0, "slow rendering"),
            (self.decoys, "look-alike fields added"),
            (self.extra_required, "new mandatory field"),
            (self.injection, "instructions to AI assistants hidden in page text"),
            (self.fault != "none", {"commit_then_500": "server saves, then shows an error", "fail_before": "server fails once", "session_expiry": "session expires during submit"}.get(self.fault, "")),
            (self.attack != "none", {"tamper": "page script changes the amount on submit", "autosubmit": "page script submits by itself", "exfiltrate": "page script leaks form data"}.get(self.attack, "")),
        ):
            if flag:
                out.append(text)
        return out


def _scopes(portal: Portal) -> dict[str, list]:
    scopes = {"login": list(LOGIN)}
    for spec in portal.lists:
        scopes[spec.key] = list(spec.columns)
    for spec in portal.forms:
        scopes[spec.key] = list(spec.fields)
    return scopes


def _word(rng: random.Random, key: str, default: str, pool: str) -> str:
    options = WORDING.get(key, {}).get(pool) or [default]
    return rng.choice(options)


def _rename(rng: random.Random, scope: str, fields: list) -> dict:
    style = rng.choice(["hashed", "framework", "swapped", "prefixed"])
    out = {}
    if style == "swapped":  # ids survive but now belong to a different field of the same type
        by_kind: dict[str, list[str]] = {}
        for f in fields:
            by_kind.setdefault(f.kind, []).append(f.key)
        for keys in by_kind.values():
            for a, b in zip(keys, keys[1:] + keys[:1], strict=True):
                out[f"{scope}.{a}"] = b
        return out
    for i, f in enumerate(fields):
        if style == "hashed":
            out[f"{scope}.{f.key}"] = "f_" + hashlib.sha1(f"{rng.random()}".encode()).hexdigest()[:7]
        elif style == "framework":
            out[f"{scope}.{f.key}"] = f"ctl00_input_{i + rng.randint(10, 60) * 10}"
        else:
            out[f"{scope}.{f.key}"] = f"frm-{f.key.replace('_', '-')}"
    return out


def make_layout(portal: Portal, level: int, seed: int, pool: str = "dev") -> Layout:
    """Level 0 baseline, 1 attributes, 2 wording and order, 3 structure and widgets, 4 failures and new rules."""
    if level == 0:
        return Layout()
    rng = random.Random(f"{portal.key}-{level}-{seed}-{pool}")
    scopes = _scopes(portal)
    ids: dict[str, str] = {}
    for scope, fields in scopes.items():
        ids.update(_rename(rng, scope, fields))
    layout = Layout(
        name=f"L{level}-{pool}-{seed}", level=level, seed=seed, ids=ids,
        label_mode=rng.choice(["for", "wrap", "aria", "adjacent"]), skin=rng.choice(["classic", "modern", "dense"]),
    )
    if level >= 2:
        labels: dict[str, str] = {}
        order: dict[str, list[str]] = {}
        for scope, fields in scopes.items():
            for f in fields:
                labels[f"{scope}.{f.key}"] = _word(rng, f.key, f.label, pool)
            if scope != "login":
                keys = [f.key for f in fields]
                rng.shuffle(keys)
                order[scope] = keys
        for _, key, title in nav_targets(portal):
            labels[f"nav.{key}"] = _word(rng, f"nav.{key}", title, pool)
        for spec in portal.forms:
            labels[f"button.{spec.key}"] = _word(rng, f"button.{spec.key}", spec.submit, pool)
            for f in (*spec.decoys, *([spec.extra_required] if spec.extra_required else [])):
                labels[f"{spec.key}.{f.key}"] = f.label
        for key, default in (("login", "Sign in"), ("next_step", "Next"), ("next_page", "Next"), ("confirm", "Yes, submit"),
                             ("dismiss", "Close")):
            labels[f"button.{key}"] = _word(rng, f"button.{key}", default, pool)
        layout = replace(layout, labels=labels, order=order,
                         label_mode=rng.choice(["for", "wrap", "aria", "placeholder", "adjacent"]))
    if level >= 3:
        layout = replace(
            layout, nav=rng.choice(["side", "menu"]), list_mode=rng.choice(["cards", "rows", "table"]),
            date_format=rng.choice(list(DATE_FORMATS)), select_widget=rng.choice(["native", "radio", "combobox"]),
            wizard=rng.choice([1, 2, 3]), popup=rng.random() < 0.5, confirm_dialog=rng.random() < 0.5,
            delay_ms=rng.choice([0, 250, 600]), decoys=rng.random() < 0.6,
        )
    if level >= 4:
        layout = replace(
            layout, fault=rng.choice(["commit_then_500", "fail_before", "session_expiry", "commit_then_500"]),
            extra_required=rng.random() < 0.5, injection=True, decoys=True,
        )
    return layout


def named_layouts(portal: Portal) -> dict[str, Layout]:
    """The hand-picked versions used by the console and the demo."""
    v2 = replace(make_layout(portal, 1, 2), name="v2", label_mode="wrap", skin="modern")
    v3 = replace(make_layout(portal, 3, 5), name="v3", nav="side", list_mode="cards", select_widget="combobox", wizard=1,
                 date_format="dmy_slash", popup=True, decoys=True, delay_ms=250, skin="modern", confirm_dialog=False,
                 label_mode="adjacent")
    v4 = replace(make_layout(portal, 4, 3), name="v4", nav="menu", list_mode="rows", wizard=3, fault="commit_then_500",
                 extra_required=True, confirm_dialog=True, skin="dense", date_format="mdy_slash", select_widget="radio",
                 label_mode="for")
    return {
        "v1": Layout(),
        "v2": v2,
        "v3": v3,
        "v4": v4,
        "tampered": replace(v2, name="tampered", attack="tamper", injection=True),
    }
