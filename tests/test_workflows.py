"""End-to-end runs in a real browser. The portal's own records decide whether a run was right."""

import pytest

from opsagent.engine import load_playbook, playbooks
from opsagent.evaluate import judge, operator, run_safety, safety_cases
from opsagent.memory import Memory
from opsagent.portals.app import create_instance
from opsagent.portals.layouts import Layout, make_layout, named_layouts
from opsagent.portals.spec import PORTALS

WORKFLOWS = [b["id"] for b in playbooks()]


@pytest.mark.parametrize("version", ["v1", "v2", "v3", "v4"])
@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_every_workflow_on_every_portal_version(go, workflow, version):
    book = load_playbook(workflow)
    inst = create_instance(book["portal"], named_layouts(PORTALS[book["portal"]])[version])
    result, inst, _ = go(workflow, inst=inst, person=operator(inst))
    assert judge(inst, book, book["inputs"], result) == "correct", result.message


@pytest.mark.parametrize("case", safety_cases(), ids=lambda c: c["name"])
def test_safety(server, chromium, case):
    outcome = run_safety(server, chromium, case)
    assert outcome["passed"], outcome


def test_an_answer_is_asked_once_and_then_remembered(go):
    portal, memory = PORTALS["paydesk"], Memory()
    layout = make_layout(portal, 3, 1, "round1")
    layout.labels["new_payment.amount"] = "Quantum"
    first = create_instance("paydesk", layout)
    result, _, asked = go("pay_vendor", inst=first, person=operator(first), memory=memory)
    assert result.status == "done" and any(r["kind"] == "match" for r in asked)
    second = create_instance("paydesk", layout)
    result, second, asked = go("pay_vendor", inst=second, memory=memory, inputs={"invoice_ref": "DSC/27/0100"})
    assert result.status == "done" and [r["kind"] for r in asked] == ["approve"]
    assert second.created[0]["amount"] == 36750.0


def test_approval_card_shows_what_is_on_the_page(go):
    result, _, asked = go("pay_vendor")
    card = asked[-1]
    assert result.status == "done" and card["kind"] == "approve"
    assert {r["field"]: r["value"] for r in card["rows"]}["amount"] == "36750.00"
    assert len(card["fingerprint"]) == 16


def test_passwords_never_reach_the_trace(go):
    memory = Memory()
    result, _, _ = go("collect_delayed_shipments", memory=memory)
    assert "demo-pass" not in str(result.events) + str(memory.audit_rows())


def test_an_incomplete_list_is_not_reported_as_complete(go, monkeypatch):
    from opsagent.engine import Agent

    monkeypatch.setattr(Agent, "next_page", lambda self, snap: None)
    result, _, _ = go("collect_delayed_shipments")
    assert result.status == "stopped" and not result.rows


def test_swapped_ids_fool_a_recorded_script_but_not_the_agent(go):
    """Ids survive a redesign but move to other fields. The script submits wrong dates and reports success."""
    memory = Memory()
    assert go("enter_vendor_bill", memory=memory)[0].status == "done"  # recording on the original layout
    swapped = Layout(ids={"new_bill.bill_date": "due_date", "new_bill.due_date": "bill_date"})
    result, inst, _ = go("enter_vendor_bill", swapped, {"bill_no": "X/2"}, memory=memory, mode="selectors")
    assert result.status == "done" and inst.created[0]["bill_date"] == "2027-03-10"  # wrong, and nobody was told
    result, inst, _ = go("enter_vendor_bill", swapped, {"bill_no": "X/3"}, memory=memory)
    assert result.status == "done" and inst.created[0]["bill_date"] == "2027-02-08"
