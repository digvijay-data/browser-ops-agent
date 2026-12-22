"""Finding the right field when ids, wording and order have changed.

The matcher scores every expected field against every field on the page, then solves for the best one-to-one
assignment. A match is accepted only when it is strong and clearly better than the alternatives. Otherwise the
field is left open and the agent asks. A question costs a minute, a wrong amount in a ledger costs a lot more.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import numpy as np
import yaml
from rapidfuzz.fuzz import ratio
from scipy.optimize import linear_sum_assignment

from opsagent.normalize import column_date_format, parse_date, parse_money, tokens

VOCABULARY = yaml.safe_load((Path(__file__).with_name("vocabulary.yaml")).read_text(encoding="utf-8"))
ACCEPT = 0.72
MARGIN = 0.12

# Which HTML input types can hold each kind of value.
COMPATIBLE = {
    "select": {"select", "radio", "combobox"},
    "password": {"password"},
    "date": {"date", "text"},
    "money": {"text", "number"},
    "email": {"email", "text"},
    "tel": {"tel", "text", "number"},
    "textarea": {"textarea", "text"},
    "text": {"text", "textarea", "search", "email", "number", "tel"},
}


@dataclass
class Match:
    concept: str
    ref: str = ""
    label: str = ""
    score: float = 0.0
    margin: float = 0.0
    how: str = "unresolved"  # recorded | wording | learned | llm | human | unresolved
    candidates: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.how != "unresolved"


def kind_of(concept: str) -> str:
    return VOCABULARY["fields"].get(concept, {}).get("kind", "text")


@cache
def _known_words(names: tuple[str, ...]) -> frozenset[str]:
    return frozenset(t for n in names for t in tokens(n))


@cache
def similarity(text: str, names: tuple[str, ...]) -> float:
    """1.0 for the same words in any order. Words the concept has never been described with count against it."""
    have = tokens(text)
    if not have:
        return 0.0
    best = 0.0
    for name in names:
        want = tokens(name)
        if not want:
            continue
        hits = sum(any(w == h or (len(w) > 4 and ratio(w, h) >= 86) for h in have) for w in want)
        back = sum(any(w == h or (len(h) > 4 and ratio(w, h) >= 86) for w in want) for h in have)
        if hits and back:
            recall, precision = hits / len(want), back / len(have)
            best = max(best, 2 * recall * precision / (recall + precision))
    strangers = sum(1 for h in have if h not in _known_words(names))
    return max(0.0, best - 0.15 * min(strangers, 2))


def names_for(concept: str, learned: dict[str, list[str]] | None = None) -> tuple[str, ...]:
    base = VOCABULARY["fields"].get(concept, {}).get("names", [concept.replace("_", " ")])
    return tuple([*base, *(learned or {}).get(concept, [])])


def score_field(concept: str, value: str, el: dict, learned: dict | None = None, only_choice: bool = False) -> float:
    """only_choice: this is the single list on the form that offers the wanted value, which says more than its label."""
    kind = kind_of(concept)
    if el["type"] not in COMPATIBLE.get(kind, {"text"}):
        return 0.0
    names = names_for(concept, learned)
    text = max((similarity(x, names) for x in el["labels"]), default=0.0)
    if not el["labels"]:  # nothing readable on screen, fall back to the control's name
        text = 0.8 * similarity(el["name"], names)
    if kind == "date" and el["type"] == "text" and text < 0.5 and "date" not in tokens(" ".join(el["labels"])):
        text *= 0.6
    if kind == "select" and value:
        options = {o.casefold() for o in el["options"]}
        text = min(1.0, max(text, 0.4 if only_choice else 0.0) + 0.4) if value.casefold() in options else 0.0
    return round(text, 4)


def match_fields(wanted: dict[str, str], elements: list[dict], recorded: dict | None = None,
                 learned: dict | None = None, *, heal: bool = True) -> dict[str, Match]:
    """Map each wanted concept to one page element, or leave it unresolved.

    recorded: concept -> {selector, label} from the last good run. It is trusted only if the wording still agrees,
    because an id can survive a redesign and end up on a different field.
    """
    recorded = recorded or {}
    result: dict[str, Match] = {}
    if not heal:  # plain selector replay, used as the baseline in the evaluation
        for concept in wanted:
            sel = recorded.get(concept, {}).get("selector")
            el = next((e for e in elements if sel and e["selector"] == sel), None)
            result[concept] = Match(concept, el["ref"], " / ".join(el["labels"]), 1.0, 1.0, "recorded") if el else Match(concept)
        return result
    if not wanted:
        return result
    concepts = list(wanted)
    if not elements:
        return {c: Match(c) for c in concepts}
    offers = {c: sum(wanted[c].casefold() in {o.casefold() for o in e["options"]} for e in elements) for c in concepts}
    scores = np.array([[score_field(c, wanted[c], e, learned, offers[c] == 1) for e in elements] for c in concepts])
    rows, cols = linear_sum_assignment(-scores)
    picked = dict(zip(rows.tolist(), cols.tolist(), strict=True))
    for i, concept in enumerate(concepts):
        order = np.argsort(-scores[i])
        shortlist = [{"ref": elements[j]["ref"], "label": " / ".join(elements[j]["labels"]) or elements[j]["name"],
                      "score": float(scores[i, j])} for j in order[:4] if scores[i, j] > 0]
        match = Match(concept, candidates=shortlist)
        result[concept] = match
        if i not in picked:
            continue
        j = picked[i]
        score = float(scores[i, j])
        # Rivals: another free element for this concept, or another concept that wants the same element more.
        taken = {c for r, c in picked.items() if r != i and scores[r, c] >= ACCEPT}
        rival = max((float(scores[i, k]) for k in range(len(elements)) if k != j and k not in taken), default=0.0)
        match.score, match.margin = score, round(score - rival, 4)
        el = elements[j]
        if score >= ACCEPT and match.margin >= MARGIN:
            rec = recorded.get(concept, {})
            same = bool(rec.get("selector")) and rec["selector"] == el["selector"] and rec.get("label") == " / ".join(el["labels"])
            base = max((similarity(x, names_for(concept)) for x in el["labels"]), default=0.0)
            with_learned = max((similarity(x, names_for(concept, learned)) for x in el["labels"]), default=0.0)
            match.ref, match.label = el["ref"], " / ".join(el["labels"]) or el["name"]
            match.how = "recorded" if same else "learned" if with_learned > base else "wording"
    return result


def _value_fit(kind: str, samples: list[str]) -> float:
    """How well a column's values look like the expected kind."""
    if not samples:
        return 0.5
    if kind == "money":
        return sum(parse_money(s) is not None and ("₹" in s or "." in s) for s in samples) / len(samples)
    if kind == "date":
        return 1.0 if column_date_format(samples) or all(parse_date(s) for s in samples) else 0.0
    looks_other = all(parse_date(s) for s in samples) or all("₹" in s for s in samples)
    return 0.0 if looks_other else 1.0


def match_columns(concepts: list[str], records: list[list[list[str]]], learned: dict | None = None,
                  patterns: dict[str, str] | None = None) -> dict[str, Match]:
    """Map list columns (or card captions) to concepts using both the heading and what the values look like."""
    import re

    headers: list[str] = []
    for rec in records:
        headers.extend(h for h, _ in rec if h and h not in headers)
    if not headers:
        return {c: Match(c) for c in concepts}
    values = {h: [v for rec in records for k, v in rec if k == h and v] for h in headers}
    table = np.zeros((len(concepts), len(headers)))
    for i, c in enumerate(concepts):
        names = names_for(c, learned)
        for j, h in enumerate(headers):
            fit = _value_fit(kind_of(c), values[h])
            text = similarity(h, names)
            pattern = (patterns or {}).get(c)
            if pattern and values[h]:
                hit = sum(bool(re.fullmatch(pattern, v)) for v in values[h]) / len(values[h])
                text = min(1.0, text + 0.5) if hit == 1 else text * 0.3
            table[i, j] = text * (0.35 + 0.65 * fit)
    rows, cols = linear_sum_assignment(-table)
    picked = dict(zip(rows.tolist(), cols.tolist(), strict=True))
    out = {}
    for i, c in enumerate(concepts):
        m = Match(c, candidates=[{"ref": headers[j], "label": headers[j], "score": float(table[i, j])}
                                 for j in np.argsort(-table[i])[:4] if table[i, j] > 0])
        if i in picked:
            j = picked[i]
            taken = {k for r, k in picked.items() if r != i and table[r, k] >= ACCEPT}
            rival = max((float(table[i, k]) for k in range(len(headers)) if k != j and k not in taken), default=0.0)
            m.score, m.margin = float(table[i, j]), float(table[i, j]) - rival
            if m.score >= ACCEPT and m.margin >= MARGIN:
                m.ref, m.label, m.how = headers[j], headers[j], "wording"
        out[c] = m
    return out


def text_score(text: str, names: list[str]) -> float:
    if text.strip().casefold() in {n.casefold() for n in names}:
        return 1.0
    return similarity(text, tuple(names))


def classify_button(el: dict) -> str:
    """link | back_out | dismiss | advance | commit. A submit button with unknown wording counts as commit."""
    if el["tag"] == "link":
        return "link"
    words = VOCABULARY["buttons"]
    if el["type"] == "reset" or text_score(el["text"], words["back_out"]) >= 0.9:
        return "back_out"
    if el["type"] == "submit":
        return "commit"
    if text_score(el["text"], words["dismiss"]) >= 0.9:
        return "dismiss"
    if text_score(el["text"], words["advance"]) >= 0.9 and not el["in_dialog"]:
        return "advance"
    return "other"
