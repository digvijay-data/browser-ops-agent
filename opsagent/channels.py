"""How the agent reaches a person. A channel receives a request and returns an answer, or None if nobody is there."""

from __future__ import annotations

import threading
from typing import Protocol


class Channel(Protocol):
    def ask(self, request: dict) -> dict | None: ...


class Nobody:
    """Unattended run: every question ends the run safely."""

    def ask(self, request: dict) -> dict | None:
        return None


class Scripted:
    """Answers from a function. Used by the tests and the evaluation."""

    def __init__(self, answer):
        self.answer, self.requests = answer, []

    def ask(self, request: dict) -> dict | None:
        self.requests.append(request)
        return self.answer(request)


class Terminal:
    def ask(self, request: dict) -> dict | None:
        kind = request["kind"]
        print(f"\n--- {request['title']} ---")
        if kind == "approve":
            for row in request["rows"]:
                print(f"  {row['label']:<28} {row['value']:<34} {row['how']}")
            for row in request["other"]:
                print(f"  also on the form: {row['name']} = {row['value']}")
            print(f"  Why you are asked: {request['reason']}")
            return {"approved": input("Submit this? [y/N] ").strip().lower() == "y", "by": "terminal"}
        if kind == "match":
            picks = {}
            for item in request["items"]:
                print(f"\n  {item['concept'].replace('_', ' ')} (value: {item['value']})")
                for i, o in enumerate(item["options"], 1):
                    print(f"    {i}. {o['label']}")
                reply = input("  Number, or empty to stop: ").strip()
                if not reply.isdigit() or not 0 < int(reply) <= len(item["options"]):
                    return None
                picks[item["concept"]] = item["options"][int(reply) - 1]["ref"]
            return {"matches": picks}
        choices = request.get("options", [])
        for i, c in enumerate(choices, 1):
            print(f"  {i}. {c['label'] if isinstance(c, dict) else c}")
        reply = input("Your answer (number or text, empty to stop): ").strip()
        if not reply:
            return None
        picked = choices[int(reply) - 1] if reply.isdigit() and 0 < int(reply) <= len(choices) else reply
        if kind == "pick":
            return {"ref": picked["ref"]} if isinstance(picked, dict) else None
        return {"value": picked}


class Waiting:
    """Parks the run until the web console posts an answer."""

    def __init__(self, on_request, timeout: float = 1800):
        self.on_request, self.timeout = on_request, timeout
        self.ready, self.answer = threading.Event(), None

    def ask(self, request: dict) -> dict | None:
        self.ready.clear()
        self.answer = None
        self.on_request(request)
        self.ready.wait(self.timeout)
        self.on_request(None)
        return self.answer

    def reply(self, answer: dict | None) -> None:
        self.answer = answer
        self.ready.set()
