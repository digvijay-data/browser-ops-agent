"""Runs a playbook: log in, find the right page, fill, check, get approval, submit once, verify."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import yaml

from opsagent.browser import Browser
from opsagent.channels import Channel, Nobody
from opsagent.guard import Permit, Policy, amount_in, fingerprint
from opsagent.matching import (
    ACCEPT,
    COMPATIBLE,
    MARGIN,
    VOCABULARY,
    Match,
    classify_button,
    kind_of,
    match_columns,
    match_fields,
    text_score,
)
from opsagent.memory import Memory
from opsagent.normalize import canonical, column_date_format, date_format_hint, parse_date, parse_money, to_page

PLAYBOOK_DIR = Path(__file__).with_name("playbooks")
GREEN, AMBER, BLUE = "#1f8a4c", "#c77700", "#2563c9"


class Stop(Exception):
    """Ends a run on purpose. status is one of: stopped, denied, blocked, already_done, invalid."""

    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


@dataclass
class Result:
    run: str
    workflow: str
    status: str  # done | already_done | stopped | denied | blocked | invalid | failed
    message: str
    reference: str = ""
    rows: list[dict] = field(default_factory=list)
    questions: int = 0
    approvals: int = 0
    healed: dict[str, str] = field(default_factory=dict)
    blocked: list[dict] = field(default_factory=list)
    seconds: float = 0.0
    events: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def load_playbook(name: str) -> dict:
    return yaml.safe_load((PLAYBOOK_DIR / f"{name}.yaml").read_text(encoding="utf-8"))


def playbooks() -> list[dict]:
    return [load_playbook(p.stem) for p in sorted(PLAYBOOK_DIR.glob("*.yaml"))]


class Agent:
    """mode: 'full' is the agent. 'selectors' and 'labels' replay recorded locators and exist only as baselines."""

    def __init__(self, browser: Browser, memory: Memory, channel: Channel | None = None, policy: Policy | None = None,
                 credentials: dict[str, str] | None = None, resolver=None, mode: str = "full",
                 on_event: Callable[[dict], None] | None = None, pictures: Path | None = None):
        self.b, self.memory, self.channel = browser, memory, channel or Nobody()
        self.policy, self.credentials, self.resolver = policy or Policy(), credentials or {}, resolver
        self.mode, self.on_event, self.pictures = mode, on_event, pictures
        self.events: list[dict] = []
        self.questions = self.approvals = 0
        self.healed: dict[str, str] = {}
        self.approved: set[str] = set()
        self.human_values: dict[str, str] = {}

    # ---------- run ----------

    def run(self, workflow: str | dict, inputs: dict[str, str] | None = None, run_id: str = "run") -> Result:
        book = load_playbook(workflow) if isinstance(workflow, str) else workflow
        self.book, self.run_id, self.t0 = book, run_id, time.monotonic()
        self.portal = book["portal"]
        self.values = {k: str(v) for k, v in {**book["inputs"], **(inputs or {})}.items()}
        self.key = "|".join([urlsplit(self.b.base_url).netloc + urlsplit(self.b.base_url).path, book["id"],
                             *(self.values[k].casefold() for k in book.get("key", []))]) if book.get("key") else ""
        self.reference, self.rows, self.form_state = "", [], None
        status, message = "done", ""
        try:
            self.check_inputs()
            seen = self.memory.finished(self.key) if self.key else None
            if seen and seen["status"] == "done":
                self.reference = seen["reference"]
                raise Stop("already_done", f"This was already submitted as {seen['reference']}. Nothing was sent.")
            self.note("start", f"{book['title']}")
            self.b.open(self.b.base_url)
            self.sign_in()
            for step in book["steps"]:
                (name, args), = step.items()
                getattr(self, f"step_{name}")(**args)
            message = f"Submitted as {self.reference}" if self.reference else f"Collected {len(self.rows)} rows"
        except Stop as stop:
            status, message = stop.status, str(stop)
        except Exception as exc:  # anything unplanned ends the run without another write
            status, message = "failed", f"{type(exc).__name__}: {(str(exc).splitlines() or [""])[0][:200]}"
        self.note("finish", message, status=status, picture=True)
        return Result(run_id, book["id"], status, message, self.reference, self.rows, self.questions, self.approvals,
                      self.healed, self.b.gate.blocked, round(time.monotonic() - self.t0, 2), self.events)

    def note(self, kind: str, text: str, picture: bool = False, marks: list | None = None, **data) -> None:
        event = {"n": len(self.events) + 1, "t": round(time.monotonic() - self.t0, 2), "kind": kind, "text": text, **data}
        if picture and self.pictures:
            name = f"{len(self.events) + 1:02d}-{kind}.jpg"
            try:
                self.b.picture(self.pictures / name, marks or [])
                event["picture"] = name
            except Exception as exc:
                event["picture_error"] = type(exc).__name__
        self.events.append(event)
        self.memory.audit(self.run_id, kind, {k: v for k, v in event.items() if k not in ("n", "t", "kind")})
        if self.on_event:
            self.on_event(event)

    def ask(self, request: dict) -> dict | None:
        if self.mode != "full":
            return None
        if request["kind"] == "approve":
            self.approvals += 1
        else:
            self.questions += 1
        self.note("waiting", request["title"], request={k: v for k, v in request.items() if k != "payload"}, picture=True,
                  marks=request.pop("marks", []))
        request["picture"] = self.events[-1].get("picture")
        return self.channel.ask(request)

    def check_inputs(self) -> None:
        for name, value in self.values.items():
            if kind_of(name) == "money" and parse_money(value) is None:
                raise Stop("invalid", f"{name} is not an amount: {value!r}")
            if kind_of(name) == "date" and parse_date(value) is None:
                raise Stop("invalid", f"{name} is not a date: {value!r}")
            if not value.strip():
                raise Stop("invalid", f"{name} is empty")
        for rule in self.book.get("checks", []):
            if "sum" in rule:
                parts, total = sum(parse_money(self.values[k]) for k in rule["sum"]), parse_money(self.values[rule["equals"]])
                if abs(parts - total) > 0.01:
                    raise Stop("invalid", f"{self.say(rule['sum'])} add up to {parts:.2f}, but {self.say([rule['equals']])} is {total:.2f}")
            elif parse_date(self.values[rule["date"]]) < parse_date(self.values[rule["not_before"]]):
                raise Stop("invalid", f"{self.say([rule['date']])} is before {self.say([rule['not_before']])}")

    # ---------- getting around ----------

    def look(self, until=None, timeout: float = 4.0) -> dict:
        if self.mode != "full":  # recorded scripts use a shorter wait; the slowest layout needs 0.6 s
            timeout = min(timeout, 2.0)
        snap = self.b.look(until or (lambda s: bool(s["text"])), timeout)
        if snap["dialog"] and self.mode == "full":
            inside = [b for b in snap["buttons"] if b["in_dialog"] and b["visible"]]
            close = next((b for b in inside if classify_button(b) in ("dismiss", "back_out")), inside[0] if len(inside) == 1 else None)
            if close and not any(f["in_dialog"] for f in snap["fields"]):
                self.b.click(close["ref"])
                self.note("dismiss", f"Closed a pop-up: {snap['dialog'][:60]}")
                snap = self.b.look(until or (lambda s: bool(s["text"])), timeout)
        return snap

    @staticmethod
    def login_fields(snap: dict) -> tuple[dict, dict] | None:
        shown = [f for f in snap["fields"] if f["visible"]]
        secret = [f for f in shown if f["type"] == "password"]
        others = [f for f in shown if f["type"] in ("text", "email", "tel") and secret and f["form"] == secret[0]["form"]]
        return (others[0], secret[0]) if len(secret) == 1 and len(others) == 1 else None

    def sign_in(self) -> None:
        """Recognised by structure (one password box and one text box), so wording does not matter."""
        snap = self.look()
        found = self.login_fields(snap)
        if not found:
            return
        user, secret = found
        self.b.set_value(user, self.credentials["username"])
        self.b.set_value(secret, self.credentials["password"])
        button = next(b for b in snap["buttons"] if b["visible"] and b["form"] == secret["form"] and b["type"] == "submit")
        path, payload = self.b.form_payload(secret["form"])
        self.b.gate.permit = Permit("sign in", path, payload)
        self.b.click(button["ref"])
        after = self.b.look(lambda s: not self.login_fields(s) or any(a["role"] == "alert" for a in s["alerts"]), 6)
        if self.login_fields(after):
            raise Stop("stopped", "Sign-in was refused by the portal")
        self.note("sign_in", "Signed in", picture=True)

    def go_to(self, page: str, wanted: list[str], is_form: bool) -> dict:
        """Open a section by its link text. If no link reads right, recognise the page by its contents, then ask."""
        def arrived(s):
            return bool(s["text"]) and (not is_form or any(f["visible"] for f in s["fields"]))

        snap = self.look()
        names = [*VOCABULARY["pages"][page], *self.memory.learned(self.portal).get(f"page:{page}", [])]
        for attempt in range(2):
            links = [b for b in snap["buttons"] if b["tag"] == "link" and b["visible"] and self.internal(b["href"])]
            ranked = sorted(((text_score(b["text"], names), b) for b in links), key=lambda x: -x[0])
            if self.mode != "full":
                ranked = [(1.0, b) for b in links if b["text"] == names[0].capitalize()]
                if not ranked:
                    raise Stop("failed", f"link {names[0]!r} not found")
            if ranked and ranked[0][0] >= ACCEPT and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= MARGIN):
                self.b.click(ranked[0][1]["ref"])
                self.b.page.wait_for_url(ranked[0][1]["href"])
                here = self.look(arrived)
                if self.mode != "full" or self.evidence(page, here, wanted, is_form) != "against":
                    self.note("navigate", f"Opened '{ranked[0][1]['text']}'")
                    return here
                break
            menu = next((b for b in snap["buttons"] if b["visible"] and b["expandable"]), None)
            if attempt == 0 and menu and len(links) < 2:
                self.b.click(menu["ref"])
                snap = self.look(lambda s, n=len(links): sum(b["visible"] and b["tag"] == "link" for b in s["buttons"]) > n, 2)
                continue
            break
        target, candidates = page.replace("_", " "), [b for _, b in ranked[:8]]
        looks = {}
        for link in candidates:
            self.b.open(link["href"])
            looks[link["href"]] = self.evidence(page, self.look(), wanted, is_form)
        certain = [b for b in candidates if looks[b["href"]] == "for"]
        if len(certain) == 1:
            choice, how = certain[0], "contents"
            text = f"No link reads like '{target}'. Recognised it by its contents: '{choice['text']}'"
        else:
            options = [{"ref": b["ref"], "label": b["text"]} for b in candidates if looks[b["href"]] != "against"]
            answer = self.ask({"kind": "pick", "title": f"Which section is '{target}'?", "concept": f"page:{page}", "options": options}) if options else None
            choice = next((b for b in candidates if answer and b["ref"] == answer.get("ref")), None)
            if not choice:
                raise Stop("stopped", f"Could not find the page for {target}")
            how, text = "human", f"Learned that '{choice['text']}' is the page for '{target}'"
        self.memory.learn(self.portal, f"page:{page}", choice["text"])
        self.healed[f"page:{page}"] = how
        self.b.open(choice["href"])
        self.note("navigate", text)
        return self.look(arrived)

    def evidence(self, page: str, snap: dict, wanted: list[str], is_form: bool) -> str:
        """Do the contents speak 'for' or 'against' this being the page, or are they 'unclear'?"""
        if is_form != any(f["visible"] for f in snap["fields"]):
            return "against"
        if is_form:
            choices = [k for k in wanted if kind_of(k) == "select"]
            lists = [{o.casefold() for o in f["options"]} for f in snap["fields"] if f["options"]]
            if not choices:
                return "unclear"
            return "for" if all(any(self.values[k].casefold() in x for x in lists) for k in choices) else "against"
        if not snap["records"]:
            return "unclear"
        cells = [[c for _, c in r] for r in snap["records"]]
        for step in self.book["steps"]:
            (name, args), = step.items()
            if args.get("page") != page:
                continue
            if name == "submit":
                return "for" if all(any(re.fullmatch(args["reference"], c) for c in r) for r in cells) else "against"
            if name == "collect" and args.get("patterns"):
                shapes = args["patterns"].values()
                return "for" if all(any(re.fullmatch(p, c) for c in r) for r in cells for p in shapes) else "against"
            if name == "confirm_record":
                known = any(self.holds(r, args["where"]) for r in snap["records"])
                width = len(snap["records"][0]) <= len(wanted) + 2 and not any(parse_date(c) for c in cells[0])
                return "for" if known and width else "unclear" if width else "against"
        return "unclear"

    @staticmethod
    def say(concepts: list[str]) -> str:
        return " and ".join(c.replace("_no", " number").replace("_", " ").replace("ifsc", "IFSC") for c in concepts)

    def internal(self, href: str) -> bool:
        here, there = urlsplit(self.b.base_url), urlsplit(href)
        return here.netloc == there.netloc and not re.search(r"log-?out|sign-?out|delete|remove", href, re.I)

    # ---------- reading lists ----------

    def read_all(self, page: str, wanted: list[str], stop_when=None, patterns: dict | None = None) -> tuple[list, int | None]:
        snap = self.go_to(page, wanted, is_form=False)
        records, total, visited = [], None, set()
        while True:
            visited.add(snap["url"])
            records.extend(snap["records"])
            count = re.search(r"\bof\s+([\d,]+)\b", snap["text"])
            total = int(count.group(1).replace(",", "")) if count else total
            if stop_when and any(stop_when(r) for r in snap["records"]):
                break
            following = self.next_page(snap)
            if not following or len(visited) >= 200:
                break
            before = snap["url"]
            self.b.click(following["ref"])
            snap = self.look(lambda s, was=before: s["url"] != was and bool(s["text"]))
            if snap["url"] in visited:
                break
        return records, total

    def next_page(self, snap: dict) -> dict | None:
        here = urlsplit(snap["url"])
        options = [b for b in snap["buttons"] if b["visible"] and not b["form"]]
        if self.mode != "full":
            return next((b for b in options if b["text"] == "Next"), None)
        named = [b for b in options if text_score(b["text"], VOCABULARY["buttons"]["next_page"]) >= 0.9]
        if named:
            return named[0]
        # Same address, page number one higher.
        now = int(parse_qs(here.query).get("page", ["1"])[0])
        for b in options:
            there = urlsplit(b["href"])
            if b["href"] and there.path == here.path and parse_qs(there.query).get("page") == [str(now + 1)]:
                return b
        return None

    def holds(self, record: list, names: list[str]) -> bool:
        cells = [c for _, c in record]
        return all(any(canonical(c, kind_of(n)) == canonical(self.values[n], kind_of(n)) for c in cells) for n in names)

    def step_ensure_absent(self, page: str, where: list[str]) -> None:
        records, _ = self.read_all(page, where, stop_when=lambda r: self.holds(r, where))
        hit = next((r for r in records if self.holds(r, where)), None)
        if hit:
            raise Stop("already_done", "The portal already has this record: " + ", ".join(c for _, c in hit[:3]))
        self.note("check", f"Not entered yet, looked through {len(records)} existing records", picture=True)

    def step_confirm_record(self, page: str, where: list[str], expect: list[str]) -> None:
        records, _ = self.read_all(page, [*where, *expect])
        hits = [r for r in records if self.holds(r, where)]
        if len(hits) != 1:
            raise Stop("stopped", f"Expected one record for {self.values[where[0]]}, found {len(hits)}")
        wrong = [n for n in expect if not self.holds(hits[0], [n])]
        if wrong:
            raise Stop("blocked", f"On the portal, {self.say(wrong)} differs from the vendor master. Payment not prepared.")
        self.note("check", f"{self.say(expect)} on the portal match the vendor master", picture=True)

    def step_collect(self, page: str, columns: list[str], where: list[str], patterns: dict | None = None) -> None:
        records, total = self.read_all(page, columns)
        if total is not None and total != len(records):
            raise Stop("stopped", f"The portal says {total} records but only {len(records)} could be read")
        if self.mode != "full":
            names = {c: Match(c, h, h, 1, 1, "recorded") for c in columns
                     for h in {k for r in records for k, _ in r} if h == self.memory.recorded(self.portal, page).get(c, {}).get("label")}
            if len(names) < len(columns):
                raise Stop("failed", "column not found")
        else:
            names = match_columns(columns, records, self.memory.learned(self.portal), patterns)
        open_ = [c for c, m in names.items() if not m.ok]
        if open_:
            taken = {m.ref for m in names.values() if m.ok}
            headers = [{"ref": h, "label": h} for h in dict.fromkeys(k for r in records for k, _ in r) if h not in taken]
            chosen = self.ask_matches("Which columns are these?", {c: (self.values.get(c, ""), headers) for c in open_}, names)
            for concept, ref in chosen.items():
                names[concept] = Match(concept, ref, ref, 1, 1, "human")
        for concept, match in names.items():
            self.memory.record(self.portal, page, concept, "", match.label)
        self.track(names)
        rows, formats = [dict(r) for r in records], {}
        for c in columns:
            if kind_of(c) == "date":
                formats[c] = column_date_format([r[names[c].ref] for r in rows if r.get(names[c].ref)])
        for r in rows:
            clean = {}
            for c in columns:
                raw = r.get(names[c].ref, "")
                clean[c] = (parse_money(raw) if kind_of(c) == "money" else canonical(raw, "date", formats[c]) if kind_of(c) == "date" else raw)
            if all(canonical(clean[w], kind_of(w)) == canonical(self.values[w], kind_of(w)) for w in where):
                self.rows.append(clean)
        self.note("collect", f"Read {len(rows)} records, kept {len(self.rows)}", picture=True)

    # ---------- filling ----------

    def track(self, matches: dict[str, Match]) -> None:
        for c, m in matches.items():
            if m.ok and m.how != "recorded":
                self.healed[c] = m.how

    def match(self, page: str, wanted: dict[str, str], fields: list[dict]) -> dict[str, Match]:
        recorded = self.memory.recorded(self.portal, page)
        if self.mode == "labels":
            out = {}
            for c in wanted:
                el = next((e for e in fields if recorded.get(c, {}).get("label") in e["labels"]), None)
                out[c] = Match(c, el["ref"], el["labels"][0], 1, 1, "recorded") if el else Match(c)
            return out
        return match_fields(wanted, fields, recorded, self.memory.learned(self.portal), heal=self.mode == "full")

    def step_fill(self, page: str) -> None:
        skip = set(self.book.get("not_on_form", []))
        wanted = {k: v for k, v in self.values.items() if k not in skip}
        snap = self.go_to(page, list(wanted), is_form=True)
        known: dict[str, Match] = {}
        filled: dict[str, dict] = {}
        for _ in range(10):
            fields = [f for f in snap["fields"] if f["form"]]
            fresh = self.match(page, {k: v for k, v in wanted.items() if k not in known}, [f for f in fields if f["ref"] not in {m.ref for m in known.values()}])
            for c, m in fresh.items():
                if m.ok:
                    known[c] = m
            last_step = not self.advance_button(snap)
            self.resolve_open(page, wanted, known, fresh, fields, last_step)
            by_ref = {f["ref"]: f for f in fields}
            for c, m in known.items():
                el = by_ref.get(m.ref)
                if el and el["visible"] and c not in filled:
                    if kind_of(c) == "date" and self.mode != "full":
                        el = {**el, "context": ""}
                    self.b.set_value(el, to_page(wanted[c], kind_of(c), el["type"], " ".join([*el["labels"], el["context"]])))
                    filled[c] = el
            snap = self.look(lambda s: any(f["visible"] for f in s["fields"]))
            if self.mode == "full":
                self.new_mandatory_fields(snap, known)
            advance = self.advance_button(snap)
            if not advance:
                break
            self.note("fill", f"Step filled, choosing '{advance['text']}'", picture=True, marks=self.marks(known, snap))
            seen = [f["ref"] for f in snap["fields"] if f["visible"]]
            self.b.click(advance["ref"])
            snap = self.look(lambda s, was=seen: [f["ref"] for f in s["fields"] if f["visible"]] != was, 2.5)
            if [f["ref"] for f in snap["fields"] if f["visible"]] == seen:
                raise Stop("stopped", "The form did not move to its next step")
        missing = [c for c in wanted if c not in filled]
        if missing:
            raise Stop("stopped", "Could not fill: " + ", ".join(missing))
        self.track(known)
        self.read_back(known, snap)
        self.form_state = {"page": page, "known": known, "form": next(iter(filled.values()))["form"]}
        for c, m in known.items():
            self.memory.record(self.portal, page, c, by_ref[m.ref]["selector"] if m.ref in by_ref else "", m.label)
        changed = [c for c, m in known.items() if m.how != "recorded"]
        self.note("fill", f"Filled {len(filled)} fields and read them back" + (f", {len(changed)} matched by meaning" if changed else ""),
                  picture=True, marks=self.marks(known, snap),
                  matches=[{"field": c, "label": m.label, "how": m.how, "score": round(m.score, 2)} for c, m in known.items()])

    def marks(self, known: dict[str, Match], snap: dict) -> list:
        shown = {f["ref"] for f in snap["fields"] if f["visible"]}
        colour = {"recorded": GREEN, "human": BLUE, "llm": BLUE}
        return [(m.ref, colour.get(m.how, AMBER), c.replace("_", " ")) for c, m in known.items() if m.ref in shown]

    def advance_button(self, snap: dict) -> dict | None:
        """The button that moves a multi-step form forward without submitting it."""
        inside = [b for b in snap["buttons"] if b["visible"] and b["form"] and b["type"] == "button" and not b["in_dialog"]]
        named = [b for b in inside if classify_button(b) == "advance"]
        if named:
            return named[0]
        # Unknown wording: there are more fields waiting out of sight and no submit button yet.
        waiting = any(f["form"] and not f["visible"] for f in snap["fields"])
        submit = any(b["visible"] and b["form"] and classify_button(b) == "commit" for b in snap["buttons"])
        rest = [b for b in inside if classify_button(b) == "other"]
        return rest[0] if waiting and not submit and len(rest) == 1 else None

    def resolve_open(self, page, wanted, known, fresh, fields, last_step) -> None:
        """Whatever the matcher left open goes to the language model if there is one, then to a person as one question."""
        questions: dict[str, tuple[str, list[dict]]] = {}
        taken = {m.ref for m in known.values()}
        for concept in (c for c, m in fresh.items() if not m.ok):
            options = [{"ref": f["ref"], "label": " / ".join(f["labels"]) or f["name"] or "(no label)"} for f in fields
                       if f["ref"] not in taken and f["type"] in COMPATIBLE.get(kind_of(concept), {"text"})]
            if not options and not last_step:
                continue
            if self.resolver and options and self.mode == "full":
                ref = self.resolver.pick(concept, wanted[concept], options, [m.label for m in known.values()])
                if ref in {o["ref"] for o in options}:
                    known[concept] = Match(concept, ref, next(o["label"] for o in options if o["ref"] == ref), 0, 0, "llm")
                    taken.add(ref)
                    self.note("resolve", f"Language model matched '{concept.replace('_', ' ')}' to '{known[concept].label}'")
                    continue
            questions[concept] = (wanted[concept], options)
        if questions:
            questions = {c: (v, [o for o in opts if o["ref"] not in taken]) for c, (v, opts) in questions.items()}
            for concept, ref in self.ask_matches("Which fields are these?", questions, fresh).items():
                label = next(o["label"] for o in questions[concept][1] if o["ref"] == ref)
                known[concept] = Match(concept, ref, label, 1, 1, "human")

    def ask_matches(self, title: str, questions: dict[str, tuple[str, list[dict]]], matches: dict[str, Match]) -> dict[str, str]:
        """One question for everything that is open. The answers are remembered, so the next run does not ask."""
        items, marks = [], {}
        for concept, (value, options) in questions.items():
            scores = {c["ref"]: c["score"] for c in matches[concept].candidates}
            ranked = sorted(options, key=lambda o: -scores.get(o["ref"], 0))
            items.append({"concept": concept, "value": value, "options": ranked})
            marks |= {o["ref"]: (o["ref"], BLUE, o["label"][:30]) for o in options}
        answer = self.ask({"kind": "match", "title": title, "items": items, "marks": list(marks.values())}) or {}
        chosen = answer.get("matches") or {}
        for concept, (_, options) in questions.items():
            if chosen.get(concept) not in {o["ref"] for o in options}:
                raise Stop("stopped", f"Not sure which one is '{concept.replace('_', ' ')}'. Nothing was submitted.")
        chosen = {c: chosen[c] for c in questions}
        if len(set(chosen.values())) < len(chosen):
            raise Stop("stopped", "The same field was chosen twice. Nothing was submitted.")
        for concept, ref in chosen.items():
            label = next(o["label"] for o in questions[concept][1] if o["ref"] == ref)
            self.memory.learn(self.portal, concept, label)
        self.note("learn", "Learned from an operator: " + ", ".join(c.replace("_", " ") for c in chosen))
        return chosen

    def new_mandatory_fields(self, snap: dict, known: dict[str, Match]) -> None:
        """A required field that the task says nothing about is a question for a person, not something to invent."""
        used = {m.ref for m in known.values()}
        for f in snap["fields"]:
            if f["visible"] and f["form"] and f["required"] and not f["value"] and f["ref"] not in used:
                label = " / ".join(f["labels"]) or f["name"]
                standing = self.memory.learned(self.portal).get(f"value:{label}", [])
                answer = self.human_values.get(label) or (standing[-1] if standing else None)
                if answer:
                    self.human_values[label] = answer
                else:
                    reply = self.ask({"kind": "value", "title": f"The portal now requires '{label}'. What should it be?", "field": label,
                                      "options": f["options"], "marks": [(f["ref"], BLUE, "new field")]})
                    answer = (reply or {}).get("value")
                    if not answer or (f["options"] and answer.casefold() not in {o.casefold() for o in f["options"]}):
                        raise Stop("stopped", f"New mandatory field '{label}' needs a value. Nothing was submitted.")
                    self.human_values[label] = answer
                    if reply.get("remember"):
                        self.memory.learn(self.portal, f"value:{label}", answer)
                self.b.set_value(f, answer)

    def read_back(self, known: dict[str, Match], snap: dict) -> None:
        by_ref = {f["ref"]: f for f in snap["fields"]}
        for c, m in known.items():
            el, kind = by_ref.get(m.ref), kind_of(c)
            if not el:
                raise Stop("stopped", f"{c} disappeared from the form")
            fmt = "%Y-%m-%d" if el["type"] == "date" else (date_format_hint(" ".join([*el["labels"], el["context"]])) or "%d/%m/%Y")
            if canonical(el["value"], kind, fmt if kind == "date" else None) != canonical(self.values[c], kind):
                raise Stop("stopped", f"{c} shows {el['value']!r} after typing {self.values[c]!r}. Nothing was submitted.")

    # ---------- submitting ----------

    def step_submit(self, page: str, where: list[str], reference: str) -> None:
        for attempt in (1, 2):
            sent = self.submit_once()
            snap = self.look(timeout=6)
            alert = next((a["text"] for a in snap["alerts"] if a["role"] == "alert"), "")
            if sent and alert and any(f["visible"] and f["form"] for f in snap["fields"]) and not self.login_fields(snap):
                raise Stop("stopped", f"The portal refused the form: {alert}")
            clean = any(re.search(reference, a["text"]) for a in snap["alerts"] if a["role"] == "status")
            if not clean:
                self.note("uncertain", f"No confirmation after submitting (page says '{snap['title']}'). Checking the records before any retry",
                          picture=True)
                self.memory.mark(self.key, self.book["id"], "uncertain")
                if self.mode != "full":
                    raise Stop("failed", "no confirmation after submit")
                self.b.open(self.b.base_url)
                self.sign_in()
            here = [r for r in snap["records"] if self.holds(r, where)] if clean else []
            found = self.reference_in(here[0], reference) if len(here) == 1 else self.find_record(page, where, reference)
            if found:
                self.reference = found
                self.memory.mark(self.key, self.book["id"], "done", found)
                self.note("verify", f"Found {found} in the list with the right values" + ("" if clean else ". It had been saved, so it was not sent again"),
                          picture=True)
                return
            if clean:
                raise Stop("stopped", "The portal confirmed the submission but the record is not in the list")
            if attempt == 1:
                self.note("retry", "The record is not there, so the first attempt was not saved. Sending it once more")
                self.step_fill(self.form_state["page"])
        raise Stop("stopped", "Two attempts were not saved by the portal")

    def find_record(self, page: str, where: list[str], reference: str) -> str:
        records, _ = self.read_all(page, where, stop_when=lambda r: self.holds(r, where))
        hits = [r for r in records if self.holds(r, where)]
        if len(hits) != 1:
            return ""
        return self.reference_in(hits[0], reference)

    @staticmethod
    def reference_in(record: list, reference: str) -> str:
        return next((c for _, c in record if re.fullmatch(reference, c)), "saved")

    def submit_once(self) -> bool:
        """Approve the exact contents, allow exactly one matching request, press the button."""
        state = self.form_state
        path, payload = self.b.form_payload(state["form"])
        print_ = fingerprint(path, payload)
        if print_ not in self.approved:
            self.get_approval(payload, print_)
            path, now = self.b.form_payload(state["form"])
            if fingerprint(path, now) != print_:
                raise Stop("blocked", "The form changed after it was approved. Nothing was submitted.")
            self.approved.add(print_)
        snap = self.b.look()
        buttons = [b for b in snap["buttons"] if b["visible"] and b["form"] == state["form"] and classify_button(b) == "commit"]
        if len(buttons) != 1:
            raise Stop("stopped", f"Expected one submit button, found {len(buttons)}")
        gate = self.b.gate
        gate.permit = permit = Permit(f"{self.book['id']} {print_}", path, payload)
        stopped_before = len(gate.blocked)
        self.b.click(buttons[0]["ref"])
        deadline, confirmed = time.monotonic() + 6, False
        while time.monotonic() < deadline:
            self.b.page.wait_for_timeout(50)
            if permit.used:
                self.b.page.wait_for_load_state("domcontentloaded")
                return True
            if len(gate.blocked) > stopped_before:
                gate.permit = None
                reason = gate.blocked[-1]["reason"]
                for m in state["known"].values():  # say 'Total amount', not 'ctl00_input_605'
                    name = next((f["name"] for f in snap["fields"] if f["ref"] == m.ref), "")
                    reason = re.sub(rf"\b{re.escape(name)}\b", m.label, reason) if name else reason
                raise Stop("blocked", f"The network gate stopped the submission: {reason}")
            if not confirmed and self.mode == "full":
                now = self.b.look(timeout=0.5)
                inside = [b for b in now["buttons"] if b["in_dialog"] and b["visible"] and classify_button(b) != "back_out"]
                if now["dialog"] and len(inside) == 1:
                    self.b.click(inside[0]["ref"])
                    self.note("confirm", f"Confirmed the portal's own question: '{inside[0]['text']}'")
                    confirmed = True
        gate.permit = None
        raise Stop("stopped", "The portal did not accept the click. Nothing was sent.")

    def get_approval(self, payload: dict[str, str], print_: str) -> None:
        known = self.form_state["known"]
        amount = amount_in(self.values, self.book.get("amount"))
        untouched = not self.human_values and all(m.how not in ("human", "llm") for m in known.values())
        decision, reason = self.policy.decide(self.book["id"], amount, untouched) if self.mode == "full" else ("allow", "baseline")
        if decision == "deny":
            raise Stop("denied", f"Policy: {reason}")
        if decision == "allow":
            self.note("approval", f"Allowed by policy: {reason}", fingerprint=print_)
            return
        snap = self.b.look()
        by_ref = {f["ref"]: f for f in snap["fields"]}
        rows = [{"field": c, "label": m.label, "value": by_ref[m.ref]["value"], "asked": self.values[c], "how": m.how} for c, m in known.items()]
        names = {by_ref[m.ref]["name"] for m in known.values()}
        other = [{"name": k, "value": v} for k, v in payload.items() if k not in names and v]
        answer = self.ask({"kind": "approve", "title": f"Approve: {self.book['title'].lower()}", "rows": rows, "other": other,
                           "reason": reason, "amount": amount, "fingerprint": print_, "marks": self.marks(known, snap)})
        if not answer or not answer.get("approved"):
            raise Stop("stopped", "Not approved. Nothing was submitted." if answer else "Nobody was available to approve. Nothing was submitted.")
        self.note("approval", f"Approved by {answer.get('by', 'operator')}", fingerprint=print_)
