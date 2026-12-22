"""FastAPI app that serves portal instances. Each instance has its own data, session and layout."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import datetime
from html import escape
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from jinja2 import Template

from opsagent.portals.layouts import DATE_FORMATS, Layout
from opsagent.portals.spec import CREDENTIALS, LOGIN, PORTALS, Field, FormSpec, Portal, nav_targets, seed_records

PAGE_SIZE = 10
TEMPLATE = Template(Path(__file__).with_name("template.html").read_text(encoding="utf-8"), autoescape=True)


@dataclass
class Instance:
    id: str
    portal: Portal
    layout: Layout
    records: dict[str, list[dict]]
    sessions: set[str] = field(default_factory=set)
    created: list[dict] = field(default_factory=list)  # everything written through forms, for evaluation
    posts: int = 0
    faulted: bool = False


INSTANCES: dict[str, Instance] = {}
router = APIRouter()


def create_instance(portal: str, layout: Layout | None = None, seed: int = 7, instance_id: str | None = None) -> Instance:
    iid = instance_id or f"{portal}-{secrets.token_hex(4)}"
    inst = Instance(iid, PORTALS[portal], layout or Layout(), seed_records(portal, seed))
    INSTANCES[iid] = inst
    return inst


# ---------- formatting ----------

def _show(value, kind: str, layout: Layout) -> str:
    if kind == "money":
        return f"₹{_indian(float(value))}"
    if kind == "date":
        fmt = DATE_FORMATS[layout.date_format]
        return datetime.fromisoformat(value).strftime(fmt[0] if fmt else "%d %b %Y")
    return str(value)


def _indian(value: float) -> str:
    whole, frac = f"{value:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join([*groups, tail]) + "." + frac


def _parse(raw: str, f: Field, layout: Layout):
    raw = raw.strip()
    if not raw:
        if f.required:
            raise ValueError(f"{f.label} is required")
        return ""
    if f.kind == "money":
        return round(float(raw.replace("₹", "").replace(",", "").strip()), 2)
    if f.kind == "date":
        fmt = DATE_FORMATS[layout.date_format]
        return datetime.strptime(raw, fmt[0] if fmt else "%Y-%m-%d").date().isoformat()
    if f.kind == "select" and raw not in f.options:
        raise ValueError(f"{raw} is not a valid option")
    return raw


# ---------- widgets ----------

def _widget(scope: str, f: Field, layout: Layout) -> str:
    label = escape(layout.text(scope, f.key, f.label))
    ident = layout.ident(scope, f.key)
    req = " required" if f.required else ""
    star = " *" if f.required and layout.skin != "modern" else ""
    mode = layout.label_mode
    attrs = f'id="{ident}" name="{ident}"'
    if mode == "aria":
        attrs += f' aria-label="{label}"'
    hint, placeholder = "", ""
    fmt = DATE_FORMATS[layout.date_format]
    if f.kind == "date" and fmt:
        hint = f"<small>Format {fmt[1]}</small>"
    if mode == "placeholder":
        placeholder = f' placeholder="{label}"'

    if f.kind == "select" and layout.select_widget == "radio":
        radios = "".join(f'<label><input type="radio" name="{ident}" value="{escape(o)}"{req}> {escape(o)}</label>' for o in f.options)
        return f'<fieldset class="f radios"><legend>{label}{star}</legend>{radios}</fieldset>'
    if f.kind == "select" and layout.select_widget == "combobox":
        opts = "".join(f'<li role="option">{escape(o)}</li>' for o in f.options)
        control = (f'<div class="wrap"><button type="button" class="combo" role="combobox" aria-expanded="false" id="{ident}"'
                   f'{f" aria-label={chr(34)}{label}{chr(34)}" if mode in ("aria", "placeholder") else ""}>Choose…</button>'
                   f'<input type="hidden" name="{ident}"><ul class="list" role="listbox" hidden>{opts}</ul></div>')
    elif f.kind == "select":
        first = f'<option value="">{label if mode == "placeholder" else "Select"}</option>'
        control = f"<select {attrs}{req}>{first}" + "".join(f"<option>{escape(o)}</option>" for o in f.options) + "</select>"
    elif f.kind == "textarea":
        control = f'<textarea rows="3" {attrs}{placeholder}{req}></textarea>'
    else:
        kind = {"money": "text", "date": "text" if fmt else "date"}.get(f.kind, f.kind)
        extra = ' data-k="money" inputmode="decimal"' if f.kind == "money" else ""
        control = f'<input type="{kind}" {attrs}{placeholder}{extra}{req} autocomplete="off">'
        if mode == "placeholder" and kind == "date":
            control = f"<span>{label}</span>{control}"

    if mode == "wrap" and "combo" not in control:
        return f'<div class="f"><label>{label}{star} {control}</label>{hint}</div>'
    if mode in ("aria", "placeholder"):
        seen = f'<span aria-hidden="true">{label}{star}</span>' if mode == "aria" else ""
        return f'<div class="f">{seen}{control}{hint}</div>'
    if mode == "adjacent":
        return f'<div class="f"><span>{label}{star}</span>{control}{hint}</div>'
    return f'<div class="f"><label for="{ident}">{label}{star}</label>{control}{hint}</div>'


def _ordered(scope: str, fields, layout: Layout) -> list[Field]:
    order = layout.order.get(scope)
    return sorted(fields, key=lambda f: order.index(f.key) if f.key in order else 99) if order else list(fields)


def _form_fields(spec: FormSpec, layout: Layout) -> list[Field]:
    fields = _ordered(spec.key, spec.fields, layout)
    if layout.decoys:
        for i, d in enumerate(spec.decoys):
            fields.insert(1 + 2 * i, d)
    if layout.extra_required and spec.extra_required:
        fields.insert(len(fields) // 2, spec.extra_required)
    return fields


def _form_html(inst: Instance, spec: FormSpec) -> str:
    layout = inst.layout
    fields = _form_fields(spec, layout)
    size = -(-len(fields) // layout.wizard)
    steps = [fields[i:i + size] for i in range(0, len(fields), size)]
    body = "".join(f'<div class="step grid">{"".join(_widget(spec.key, f, layout) for f in chunk)}</div>' for chunk in steps)
    submit = escape(layout.text("button", spec.key, spec.submit))
    nxt = escape(layout.text("button", "next_step", "Next"))
    more = f'<button type="button" id="nextbtn">{nxt}</button>' if len(steps) > 1 else ""
    return (f'<form id="theform" class="card" method="post" action="{_url(inst, "form", spec.key)}">{body}'
            f'<div class="acts"><button type="reset" class="alt">Clear</button>{more}<button type="submit" id="submitbtn">{submit}</button></div></form>')


def _list_html(inst: Instance, key: str, page: int) -> str:
    spec, layout = inst.portal.list(key), inst.layout
    cols = _ordered(key, spec.columns, layout)
    rows = inst.records[key]
    chunk = rows[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]
    head = [escape(layout.text(key, c.key, c.label)) for c in cols]
    cells = [[escape(_show(r.get(c.key, ""), c.kind, layout)) for c in cols] for r in chunk]
    if layout.list_mode == "cards":
        html = '<div class="cards">' + "".join(
            "<dl>" + "".join(f"<dt>{h}</dt><dd>{v}</dd>" for h, v in zip(head, r, strict=True)) + "</dl>" for r in cells) + "</div>"
    elif layout.list_mode == "rows":
        html = "".join('<div class="rec">' + "".join(
            f'<div class="pair"><span>{h}</span><span>{v}</span></div>' for h, v in zip(head, r, strict=True)) + "</div>" for r in cells)
    else:
        html = ("<table><thead><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr></thead><tbody>"
                + "".join("<tr>" + "".join(f"<td>{v}</td>" for v in r) + "</tr>" for r in cells) + "</tbody></table>")
    last = max(1, -(-len(rows) // PAGE_SIZE))
    nxt = escape(layout.text("button", "next_page", "Next"))
    link = f'<a href="{_url(inst, "list", key)}?page={page + 1}">{nxt}</a>' if page < last else ""
    start = (page - 1) * PAGE_SIZE + 1 if rows else 0
    return f'{html}<div class="pager"><span>Showing {start} to {start + len(chunk) - 1 if rows else 0} of {len(rows)}</span>{link}</div>'


def _url(inst: Instance, kind: str, key: str = "") -> str:
    """Paths change with the layout too, so a script cannot rely on them."""
    prefix = {0: ""}.get(inst.layout.level, f"r{inst.layout.level}{inst.layout.seed}-")
    return f"/p/{inst.id}/{prefix}{kind}{'/' + key if key else ''}"


def _page(inst: Instance, title: str, body: str, *, nav: bool = True, status: int = 200, ok: str = "", error: str = "") -> HTMLResponse:
    layout = inst.layout
    links = [(_url(inst, kind, key), layout.text("nav", key, text)) for kind, key, text in nav_targets(inst.portal)] if nav else []
    html = TEMPLATE.render(
        portal=inst.portal, L=layout, title=title, body=body, nav=links, ok=ok, error=error,
        dismiss=layout.text("button", "dismiss", "Close"), confirm=layout.text("button", "confirm", "Yes, submit"))
    return HTMLResponse(html, status_code=status, headers={"Cache-Control": "no-store"})


def _login_page(inst: Instance, error: str = "") -> HTMLResponse:
    fields = "".join(_widget("login", f, inst.layout) for f in LOGIN)
    button = escape(inst.layout.text("button", "login", "Sign in"))
    body = (f'<form class="card" method="post" action="/p/{inst.id}/login" style="max-width:380px"><div class="f" style="gap:14px">{fields}'
            f'<button type="submit">{button}</button></div></form>')
    return _page(inst, "Sign in", body, nav=False, error=error)


# ---------- routes ----------

@router.get("/p/{iid}/")
def root(iid: str) -> RedirectResponse:
    return RedirectResponse(_url(INSTANCES[iid], "home"))


@router.api_route("/p/{iid}/{path:path}", methods=["GET", "POST"])
async def portal_page(iid: str, path: str, request: Request):
    inst = INSTANCES.get(iid)
    if not inst:
        return HTMLResponse("Unknown portal", status_code=404)
    form = {k: str(v) for k, v in (await request.form()).items()} if request.method == "POST" else {}
    layout = inst.layout
    if path == "login":
        if request.method == "GET":
            return _login_page(inst)
        ok = all(form.get(layout.ident("login", k)) == v for k, v in CREDENTIALS.items())
        if not ok:
            return _login_page(inst, "Wrong username or password")
        token = secrets.token_hex(8)
        inst.sessions.add(token)
        response = RedirectResponse(_url(inst, "home"), status_code=303)
        response.set_cookie("sid", token, path=f"/p/{iid}/", httponly=True, samesite="strict")
        return response
    if request.cookies.get("sid") not in inst.sessions:
        return RedirectResponse(f"/p/{iid}/login", status_code=303)
    if path == _url(inst, "home").split("/", 3)[3]:
        return _page(inst, "Home", "<p>Welcome back. Choose a section to begin.</p>")
    kind, _, key = path.partition("/")
    kind = kind.rsplit("-", 1)[-1]
    if kind == "list" and key in {x.key for x in inst.portal.lists}:
        page = max(1, int(request.query_params.get("page", 1)))
        saved = request.query_params.get("saved")
        ok = f"Saved. Reference {saved}" if saved else ""
        return _page(inst, layout.text("nav", key, inst.portal.list(key).title), _list_html(inst, key, page), ok=ok)
    if kind == "form" and key in {x.key for x in inst.portal.forms}:
        spec = inst.portal.form(key)
        title = layout.text("nav", key, spec.title)
        if request.method == "GET":
            return _page(inst, title, _form_html(inst, spec))
        return _save(inst, spec, title, form)
    return _page(inst, "Page not found", "<p>This page has moved.</p>", status=404)


def _save(inst: Instance, spec: FormSpec, title: str, form: dict[str, str]):
    layout = inst.layout
    inst.posts += 1
    first = not inst.faulted
    if first and layout.fault == "session_expiry":
        inst.faulted = True
        inst.sessions.clear()
        return RedirectResponse(f"/p/{inst.id}/login", status_code=303)
    if first and layout.fault == "fail_before":
        inst.faulted = True
        return _page(inst, "Service unavailable", "<p>Please try again later.</p>", status=503)
    values = {}
    try:
        for f in _form_fields(spec, layout):
            values[f.key] = _parse(form.get(layout.ident(spec.key, f.key), ""), f, layout)
    except ValueError as exc:
        return _page(inst, title, _form_html(inst, spec), status=422, error=f"Please correct the form: {exc}")
    numbers = [int(r[spec.ref_column].split("-")[1]) for r in inst.records[spec.saves_to]] or [1000]
    ref = f"{spec.ref_prefix}-{max(numbers) + 1}"
    row = {spec.ref_column: ref, **values, "status": "Submitted"}
    inst.records[spec.saves_to].insert(0, row)
    inst.created.append(row)
    if first and layout.fault == "commit_then_500":
        inst.faulted = True
        return _page(inst, "Something went wrong", "<p>An unexpected error occurred.</p>", status=500)
    return RedirectResponse(f"{_url(inst, 'list', spec.saves_to)}?saved={ref}", status_code=303)
