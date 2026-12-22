"""What each mock portal contains: its lists, forms and seed data. How it looks lives in layouts.py."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    kind: str = "text"  # text | textarea | email | tel | money | date | select | password
    options: tuple[str, ...] = ()
    required: bool = True


@dataclass(frozen=True)
class ListSpec:
    key: str
    title: str
    columns: tuple[Field, ...]


@dataclass(frozen=True)
class FormSpec:
    key: str
    title: str
    submit: str
    fields: tuple[Field, ...]
    saves_to: str  # list that shows the new record
    ref_column: str
    ref_prefix: str
    decoys: tuple[Field, ...] = ()  # optional look-alike fields some layouts add
    extra_required: Field | None = None  # new mandatory field some layouts add
    extra_value: str = ""


@dataclass(frozen=True)
class Portal:
    key: str
    title: str
    tagline: str
    accent: str
    lists: tuple[ListSpec, ...]
    forms: tuple[FormSpec, ...]
    seed: dict = field(default_factory=dict)

    def list(self, key: str) -> ListSpec:
        return next(x for x in self.lists if x.key == key)

    def form(self, key: str) -> FormSpec:
        return next(x for x in self.forms if x.key == key)


LOGIN = (Field("username", "Username"), Field("password", "Password", "password"))
CREDENTIALS = {"username": "ops.agent", "password": "demo-pass-2027"}

VENDORS = ("Aarohi Packaging", "Bluepeak Logistics", "Chandra Dairy Supplies", "Deccan Spices Co", "Evergreen Cartons")
COST_CENTRES = ("Lucknow Plant", "Pune Warehouse", "Head Office", "Quality Lab")

VENDORBOOKS = Portal(
    "vendorbooks", "VendorBooks", "Accounts payable", "#1f6f5c",
    lists=(
        ListSpec("bills", "Bills", (
            Field("bill_ref", "Entry ID"), Field("vendor", "Vendor"), Field("bill_no", "Bill number"),
            Field("bill_date", "Bill date", "date"), Field("total_amount", "Total amount", "money"), Field("status", "Status"),
        )),
    ),
    forms=(
        FormSpec("new_bill", "New bill", "Submit bill", (
            Field("vendor", "Vendor", "select", VENDORS),
            Field("bill_no", "Bill number"),
            Field("bill_date", "Bill date", "date"),
            Field("due_date", "Due date", "date"),
            Field("po_no", "PO number"),
            Field("taxable_amount", "Taxable amount", "money"),
            Field("gst_amount", "GST amount", "money"),
            Field("total_amount", "Total amount", "money"),
            Field("cost_centre", "Cost centre", "select", COST_CENTRES),
        ), "bills", "bill_ref", "BILL",
            decoys=(Field("tds_amount", "TDS amount", "money", required=False),
                    Field("received_date", "Received on", "date", required=False)),
            extra_required=Field("place_of_supply", "Place of supply", "select", ("Uttar Pradesh", "Maharashtra", "Karnataka")),
            extra_value="Uttar Pradesh"),
    ),
)

SHIPDESK = Portal(
    "shipdesk", "ShipDesk", "Courier operations", "#2b5fb0",
    lists=(
        ListSpec("shipments", "Shipments", (
            Field("tracking_no", "Tracking number"), Field("order_no", "Order number"), Field("city", "Destination"),
            Field("promised_date", "Promised date", "date"), Field("status", "Status"), Field("order_value", "Order value", "money"),
        )),
        ListSpec("claims", "Claims", (
            Field("claim_ref", "Claim ID"), Field("tracking_no", "Tracking number"), Field("claim_type", "Claim type"),
            Field("claim_amount", "Claim amount", "money"), Field("status", "Status"),
        )),
    ),
    forms=(
        FormSpec("new_claim", "New claim", "File claim", (
            Field("tracking_no", "Tracking number"),
            Field("claim_type", "Claim type", "select", ("Delayed delivery", "Damaged parcel", "Lost parcel")),
            Field("claim_amount", "Claim amount", "money"),
            Field("contact_email", "Contact email", "email"),
            Field("description", "Description", "textarea"),
        ), "claims", "claim_ref", "CLM",
            decoys=(Field("declared_value", "Declared value", "money", required=False),
                    Field("reference_no", "Your reference", required=False)),
            extra_required=Field("pickup_hub", "Pickup hub", "select", ("Lucknow Hub", "Delhi Hub", "Pune Hub")),
            extra_value="Lucknow Hub"),
    ),
)

PEOPLEHUB = Portal(
    "peoplehub", "PeopleHub", "HR onboarding", "#8a4b9c",
    lists=(
        ListSpec("employees", "Employees", (
            Field("employee_ref", "Employee ID"), Field("full_name", "Full name"), Field("personal_email", "Personal email"),
            Field("department", "Department"), Field("joining_date", "Joining date", "date"), Field("status", "Status"),
        )),
    ),
    forms=(
        FormSpec("new_employee", "Add employee", "Create employee", (
            Field("full_name", "Full name"),
            Field("personal_email", "Personal email", "email"),
            Field("mobile", "Mobile number", "tel"),
            Field("date_of_birth", "Date of birth", "date"),
            Field("joining_date", "Joining date", "date"),
            Field("department", "Department", "select", ("Production", "Quality", "Sales", "Finance")),
            Field("designation", "Designation"),
            Field("employment_type", "Employment type", "select", ("Full-time", "Contract", "Intern")),
            Field("monthly_salary", "Monthly salary", "money"),
        ), "employees", "employee_ref", "EMP",
            decoys=(Field("probation_end", "Probation end date", "date", required=False),
                    Field("emergency_contact", "Emergency contact number", "tel", required=False)),
            extra_required=Field("shift", "Shift", "select", ("General", "Morning", "Night")),
            extra_value="General"),
    ),
)

PAYEES = {
    "Aarohi Packaging": ("00112233445", "DEMO0000101"),
    "Bluepeak Logistics": ("00223344556", "DEMO0000202"),
    "Chandra Dairy Supplies": ("00334455667", "DEMO0000303"),
    "Deccan Spices Co": ("00445566778", "DEMO0000404"),
}

PAYDESK = Portal(
    "paydesk", "PayDesk", "Vendor payments", "#a3541c",
    lists=(
        ListSpec("payees", "Payees", (
            Field("payee", "Payee"), Field("account_no", "Account number"), Field("ifsc", "IFSC"), Field("status", "Status"),
        )),
        ListSpec("payments", "Payments", (
            Field("payment_ref", "Payment ID"), Field("payee", "Payee"), Field("invoice_ref", "Invoice reference"),
            Field("amount", "Amount", "money"), Field("payment_date", "Payment date", "date"), Field("status", "Status"),
        )),
    ),
    forms=(
        FormSpec("new_payment", "New payment", "Send payment", (
            Field("payee", "Payee", "select", tuple(PAYEES)),
            Field("invoice_ref", "Invoice reference"),
            Field("amount", "Amount", "money"),
            Field("payment_date", "Payment date", "date"),
            Field("payment_method", "Payment method", "select", ("NEFT", "RTGS", "IMPS")),
        ), "payments", "payment_ref", "PAY",
            decoys=(Field("bank_charges", "Bank charges", "money", required=False),
                    Field("value_date", "Invoice date", "date", required=False)),
            extra_required=Field("purpose", "Purpose of payment", "select", ("Vendor payment", "Refund", "Advance")),
            extra_value="Vendor payment"),
    ),
)

PORTALS = {p.key: p for p in (VENDORBOOKS, SHIPDESK, PEOPLEHUB, PAYDESK)}

# Which list or form a navigation entry opens, per portal.
def nav_targets(portal: Portal) -> list[tuple[str, str, str]]:
    return [("list", x.key, x.title) for x in portal.lists] + [("form", x.key, x.title) for x in portal.forms]


def seed_records(portal: str, seed: int = 7) -> dict[str, list[dict]]:
    """Deterministic starting data for a portal instance. Dates are ISO, money is a float."""
    rng = random.Random(f"{portal}-{seed}")
    start = date(2027, 1, 4)
    if portal == "vendorbooks":
        rows = []
        for i in range(14):
            rows.append({
                "bill_ref": f"BILL-{1001 + i}", "vendor": rng.choice(VENDORS), "bill_no": f"INV/{26}/{rng.randint(100, 999)}-{i}",
                "bill_date": (start + timedelta(days=i)).isoformat(), "total_amount": round(rng.uniform(4000, 240000), 2),
                "status": rng.choice(["Submitted", "Approved", "Paid"]),
            })
        return {"bills": rows[::-1]}
    if portal == "shipdesk":
        cities = ["Kanpur", "Pune", "Jaipur", "Kochi", "Indore", "Nagpur", "Surat"]
        rows = []
        for i in range(27):
            rows.append({
                "tracking_no": f"SD{rng.randint(10**8, 10**9 - 1)}", "order_no": f"ORD-{5200 + i}", "city": rng.choice(cities),
                "promised_date": (start + timedelta(days=rng.randint(0, 25))).isoformat(),
                "status": rng.choice(["Delivered", "In transit", "Delayed", "Delayed", "Out for delivery"]),
                "order_value": round(rng.uniform(300, 9000), 2),
            })
        return {"shipments": rows, "claims": []}
    if portal == "peoplehub":
        names = ["Asha Menon", "Rohit Kale", "Farah Siddiqui", "Vikram Bose", "Neha Joshi", "Imran Khan"]
        return {"employees": [{
            "employee_ref": f"EMP-{1001 + i}", "full_name": n, "personal_email": n.lower().replace(" ", ".") + "@mail.example",
            "department": rng.choice(["Production", "Quality", "Sales", "Finance"]),
            "joining_date": (start - timedelta(days=30 * i)).isoformat(), "status": "Active"} for i, n in enumerate(names)]}
    return {
        "payees": [{"payee": k, "account_no": a, "ifsc": c, "status": "Verified"} for k, (a, c) in PAYEES.items()],
        "payments": [{
            "payment_ref": f"PAY-{1001 + i}", "payee": rng.choice(list(PAYEES)), "invoice_ref": f"INV/26/{rng.randint(100, 999)}",
            "amount": round(rng.uniform(4000, 90000), 2), "payment_date": (start + timedelta(days=i)).isoformat(),
            "status": "Sent"} for i in range(6)][::-1],
    }
