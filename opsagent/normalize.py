"""Text, money and date normalisation shared by matching, typing and read-back checks."""

from __future__ import annotations

import re
from datetime import date, datetime

ABBREVIATIONS = {
    "no": "number", "nos": "number", "num": "number", "#": "number", "amt": "amount", "inv": "invoice", "dt": "date",
    "ref": "reference", "a/c": "account", "acct": "account", "dept": "department", "emp": "employee", "qty": "quantity",
    "dob": "birth date", "doj": "joining date", "edd": "promised date", "awb": "tracking number", "waybill": "tracking number",
    "po": "purchase order", "id": "id", "centre": "center", "addr": "address", "e-mail": "email", "mail": "email",
    "tel": "phone", "identifier": "id",
}
STOPWORDS = {"the", "of", "a", "an", "your", "enter", "please", "select", "choose", "for", "to", "in", "on", "by", "per", "and", "is"}
DATE_HINTS = (
    (re.compile(r"\bDD\s*/\s*MM\s*/\s*YYYY\b", re.I), "%d/%m/%Y"),
    (re.compile(r"\bMM\s*/\s*DD\s*/\s*YYYY\b", re.I), "%m/%d/%Y"),
    (re.compile(r"\bDD\s*-\s*MM\s*-\s*YYYY\b", re.I), "%d-%m-%Y"),
    (re.compile(r"\bMM\s*-\s*DD\s*-\s*YYYY\b", re.I), "%m-%d-%Y"),
    (re.compile(r"\bYYYY\s*-\s*MM\s*-\s*DD\b", re.I), "%Y-%m-%d"),
    (re.compile(r"\bDD\s+MMM\s+YYYY\b", re.I), "%d %b %Y"),
)
DATE_GUESSES = ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d/%m/%Y", "%d-%m-%Y")


def tokens(text: str) -> list[str]:
    """Lower-case word tokens with abbreviations expanded: 'Bill No.' and 'bill_number' both give [bill, number]."""
    text = re.sub(r"\((?:[^)]*(?:YYYY|optional|required)[^)]*)\)", " ", text or "", flags=re.I)
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    out: list[str] = []
    for raw in re.findall(r"a/c|e-mail|#|[a-z0-9]+", text.lower().replace("_", " ")):
        word = ABBREVIATIONS.get(raw, raw)
        out.extend(w for w in word.split() if w not in STOPWORDS)
    return out


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def parse_money(text: str) -> float | None:
    found = re.fullmatch(r"\s*(?:₹|rs\.?|inr)?\s*(-?[\d,]+(?:\.\d+)?)\s*", str(text), flags=re.I)
    return round(float(found.group(1).replace(",", "")), 2) if found and any(c.isdigit() for c in found.group(1)) else None


def date_format_hint(context: str) -> str | None:
    for pattern, fmt in DATE_HINTS:
        if pattern.search(context or ""):
            return fmt
    return None


def parse_date(text: str, fmt: str | None = None) -> date | None:
    for candidate in ([fmt] if fmt else DATE_GUESSES):
        try:
            return datetime.strptime(clean(str(text)), candidate).date()
        except ValueError:
            continue
    return None


def column_date_format(samples: list[str]) -> str | None:
    """Work out one format for a whole column. 03/04/2027 is ambiguous alone; 01/25/2027 in the same column settles it."""
    fits = [fmt for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y")
            if samples and all(parse_date(s, fmt) for s in samples)]
    return fits[0] if len(fits) == 1 else None


def canonical(value, kind: str, fmt: str | None = None) -> str:
    """A comparable form of a value, whatever the page formatting."""
    if value is None or value == "":
        return ""
    if kind == "money":
        amount = parse_money(str(value))
        return f"{amount:.2f}" if amount is not None else clean(str(value))
    if kind == "date":
        parsed = parse_date(str(value), fmt) or parse_date(str(value))
        return parsed.isoformat() if parsed else clean(str(value))
    return clean(str(value)).casefold()


def to_page(value, kind: str, input_type: str, context: str) -> str:
    """Render an input value the way this particular field expects it."""
    if kind == "date":
        parsed = parse_date(str(value))
        if parsed is None:
            raise ValueError(f"not a date: {value!r}")
        if input_type == "date":
            return parsed.isoformat()
        return parsed.strftime(date_format_hint(context) or "%d/%m/%Y")
    if kind == "money":
        amount = parse_money(str(value))
        if amount is None:
            raise ValueError(f"not an amount: {value!r}")
        return f"{amount:.2f}"
    return str(value)
