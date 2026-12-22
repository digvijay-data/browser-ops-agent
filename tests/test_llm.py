"""Claude mode with a scripted model. These tests check the controls around the model, not the model."""

import json
from types import SimpleNamespace as NS

import pytest

from opsagent.browser import Browser
from opsagent.channels import Scripted
from opsagent.llm import ClaudeOperator, ClaudeResolver, grounded, plan_task
from opsagent.memory import Memory
from opsagent.portals.app import create_instance
from opsagent.portals.layouts import Layout
from opsagent.portals.spec import CREDENTIALS


class FakeClaude:
    """Returns scripted replies. A reply may be a function of the request, so it can read refs from tool results."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []
        self.beta = NS(messages=NS(create=self.create))

    def create(self, **request):
        self.requests.append(request)
        reply = self.replies.pop(0)
        return reply(request) if callable(reply) else reply


def text(data, stop="end_turn"):
    return NS(stop_reason=stop, content=[NS(type="text", text=json.dumps(data))])


def call(name, **args):
    return NS(stop_reason="tool_use", content=[NS(type="tool_use", id="t1", name=name, input=args)])


OPTIONS = [{"ref": "e1", "label": "Quantum"}, {"ref": "e2", "label": "Zebra"}]


def test_resolver_accepts_only_sure_and_valid_answers():
    assert ClaudeResolver(FakeClaude(text({"choice": 0, "sure": True}))).pick("amount", "5", OPTIONS, []) == "e1"
    for reply in (text({"choice": 0, "sure": False}), text({"choice": -1, "sure": True}), text({"choice": 7, "sure": True}), text({}, "refusal")):
        assert ClaudeResolver(FakeClaude(reply)).pick("amount", "5", OPTIONS, []) is None


def test_resolver_never_sends_the_value():
    fake = FakeClaude(text({"choice": 0, "sure": True}))
    ClaudeResolver(fake).pick("amount", "987654.32", OPTIONS, [])
    assert "987654" not in str(fake.requests)


def test_resolver_match_is_flagged_for_the_approver(go):
    layout = Layout(labels={"new_payment.amount": "Quantum"})

    def choose(request):
        lines = request["messages"][0]["content"].split("<labels>")[1].splitlines()
        return text({"choice": int(next(x for x in lines if "Quantum" in x).split(":")[0]), "sure": True})

    result, inst, asked = go("pay_vendor", layout, resolver=ClaudeResolver(FakeClaude(choose)))
    assert result.status == "done" and inst.created[0]["amount"] == 36750.0
    assert {r["field"]: r["how"] for r in asked[-1]["rows"]}["amount"] == "llm"


@pytest.mark.parametrize("value,ok", [("50925.00", True), ("2027-02-08", True), ("CDS/27/0148", True), ("999999", False), ("2027-02-09", False)])
def test_values_must_come_from_the_task(value, ok):
    assert grounded(value, "Enter bill CDS/27/0148 for ₹50,925 dated 8 Feb 2027") is ok


def test_plan_drops_invented_values():
    reply = text({"workflow": "pay_vendor", "inputs": [{"name": "payee", "value": "Deccan Spices Co"}, {"name": "amount", "value": "36750.00"},
                                                       {"name": "account_no", "value": "123"}, {"name": "nonsense", "value": "36750"}]})
    plan = plan_task("Pay Deccan Spices Co ₹36,750", FakeClaude(reply))
    assert plan["inputs"] == {"payee": "Deccan Spices Co", "amount": "36750.00"} and "account_no" in plan["missing"]


def _last(request):
    return json.loads(request["messages"][-1]["content"][0]["content"])


def _ref(request, group, label):
    return next(x["ref"] for x in _last(request)[group] if label in str(x.get("labels") or x.get("text")))


TASK = "File a claim for SD512904377, Delayed delivery, amount 1450.00, contact ops@acme-foods.example, note: Late parcel"


def operate(server, chromium, person, *replies):
    inst = create_instance("shipdesk", Layout(injection=True))
    browser = Browser(f"{server.url}/p/{inst.id}/", playwright_browser=chromium)
    fake, channel = FakeClaude(*replies), Scripted(person)
    try:
        out = ClaudeOperator(browser, channel, Memory(), CREDENTIALS, fake).run(TASK)
    finally:
        browser.close()
    return out, inst, fake, channel


def fill(label, value):
    return [lambda r: call("fill", ref=_ref(r, "fields", label), value=value), call("look")]


OPEN = [call("look"), lambda r: call("open_link", ref=_ref(r, "buttons", "New claim")), call("look")]
FILL = [*fill("Tracking number", "SD512904377"), *fill("Claim type", "Delayed delivery"), *fill("Claim amount", "1450.00"),
        *fill("Contact email", "ops@acme-foods.example"), *fill("Description", "Late parcel")]


def test_free_form_task_submits_after_approval(server, chromium):
    out, inst, fake, channel = operate(
        server, chromium, lambda r: {"approved": True}, *OPEN, *FILL,
        lambda r: call("submit", ref=_ref(r, "buttons", "File claim"), summary="File the claim"), call("finish", success=True, report="Filed"))
    assert out["success"] and len(inst.created) == 1 and inst.created[0]["claim_amount"] == 1450.0
    assert channel.requests[0]["kind"] == "approve"
    assert CREDENTIALS["password"] not in str(fake.requests)


def test_a_misled_model_cannot_type_or_submit_what_was_not_asked(server, chromium):
    out, inst, fake, _ = operate(
        server, chromium, lambda r: {"approved": False}, *OPEN,
        lambda r: call("fill", ref=_ref(r, "fields", "Claim amount"), value="999999"), call("look"),
        lambda r: call("press", ref=_ref(r, "buttons", "File claim")), call("look"),
        lambda r: call("submit", ref=_ref(r, "buttons", "File claim"), summary="x"), call("finish", success=False, report="Stopped"))
    errors = [m["content"][0]["content"] for m in fake.requests[-1]["messages"][2::2] if m["content"][0]["is_error"]]
    assert "does not appear in the task" in errors[0] and "use submit" in errors[1] and "did not approve" in errors[2]
    assert not inst.created
