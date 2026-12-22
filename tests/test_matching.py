import pytest

from opsagent.matching import classify_button, match_columns, match_fields, similarity
from opsagent.normalize import canonical, column_date_format, parse_money, to_page, tokens


def field(ref, *labels, type="text", options=(), name="", selector=""):
    return {"ref": ref, "labels": list(labels), "type": type, "options": list(options), "name": name, "selector": selector}


def test_tokens_expand_abbreviations():
    assert tokens("Bill No.") == tokens("bill_number") == ["bill", "number"]
    assert tokens("Date (DD/MM/YYYY)") == ["date"]


@pytest.mark.parametrize("raw,value", [("₹1,23,456.50", 123456.5), ("Rs. 900", 900.0), ("12a", None), ("", None)])
def test_money(raw, value):
    assert parse_money(raw) == value


def test_date_is_typed_in_the_format_the_page_asks_for():
    assert to_page("2027-03-04", "date", "text", "Pay on Format MM/DD/YYYY") == "03/04/2027"
    assert to_page("2027-03-04", "date", "text", "Pay on Format DD/MM/YYYY") == "04/03/2027"
    assert to_page("2027-03-04", "date", "date", "") == "2027-03-04"


def test_column_date_format_uses_the_whole_column():
    assert column_date_format(["03/04/2027", "01/25/2027"]) == "%m/%d/%Y"
    assert column_date_format(["03/04/2027"]) is None  # ambiguous alone
    assert canonical("03/04/2027", "date", "%m/%d/%Y") == "2027-03-04"


def test_swapped_ids_do_not_fool_the_matcher():
    recorded = {"bill_date": {"selector": "#bill_date", "label": "Bill date"}, "due_date": {"selector": "#due_date", "label": "Due date"}}
    page = [field("a", "Due date", type="date", selector="#bill_date"), field("b", "Bill date", type="date", selector="#due_date")]
    wanted = {"bill_date": "2027-01-01", "due_date": "2027-02-01"}
    healed = match_fields(wanted, page, recorded)
    assert (healed["bill_date"].ref, healed["due_date"].ref) == ("b", "a")
    script = match_fields(wanted, page, recorded, heal=False)
    assert (script["bill_date"].ref, script["due_date"].ref) == ("a", "b")  # what a recorded script would do


def test_look_alike_fields_are_told_apart():
    page = [field("a", "TDS amount"), field("b", "Taxable value"), field("c", "Grand total"), field("d", "Total GST")]
    found = match_fields({"total_amount": "1", "taxable_amount": "1", "gst_amount": "1"}, page)
    assert {k: m.ref for k, m in found.items()} == {"total_amount": "c", "taxable_amount": "b", "gst_amount": "d"}


def test_two_equally_good_fields_stay_open():
    found = match_fields({"bill_date": "2027-01-01"}, [field("a", "Bill date", type="date"), field("b", "Invoice date", type="date")])
    assert not found["bill_date"].ok


def test_unknown_wording_stays_open_until_learned():
    page = [field("a", "Quantum"), field("b", "Zebra")]
    assert not match_fields({"amount": "5"}, page)["amount"].ok
    learned = match_fields({"amount": "5"}, page, learned={"amount": ["Quantum"]})["amount"]
    assert (learned.ref, learned.how) == ("a", "learned")


def test_select_is_found_by_its_choices():
    page = [field("a", "Rail", type="radio", options=["NEFT", "RTGS"]), field("b", "Zone", type="select", options=["North"])]
    assert match_fields({"payment_method": "NEFT"}, page)["payment_method"].ref == "a"


def test_columns_use_values_as_evidence():
    rows = [[["Ref", "SD123456789"], ["Reference", "ORD-1"], ["Amount", "₹10.00"]]]
    found = match_columns(["tracking_no", "order_no"], rows, patterns={"tracking_no": r"SD\d{9}", "order_no": r"ORD-\d+"})
    assert not found["tracking_no"].ok or found["tracking_no"].ref == "Ref"
    assert not found["order_no"].ok or found["order_no"].ref == "Reference"


def test_unknown_submit_button_counts_as_commit():
    button = {"tag": "button", "type": "submit", "text": "Zap", "in_dialog": False}
    assert classify_button(button) == "commit"
    assert classify_button({**button, "type": "reset"}) == "back_out"
    assert classify_button({**button, "type": "button", "text": "Next"}) == "advance"


def test_extra_words_lower_the_score():
    assert similarity("Total amount", ("total amount",)) == 1.0
    assert similarity("Bank charges amount", ("amount",)) < 0.5
