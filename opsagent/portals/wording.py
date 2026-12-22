"""Alternative wording for portal labels, buttons and navigation.

dev:     wording seen while building the agent (some of it is in the agent's vocabulary, some is not).
heldout: wording written after the agent was frozen. Only the evaluation uses it.
"""

WORDING: dict[str, dict[str, list[str]]] = {
    "username": {"dev": ["User ID", "Login ID", "Email or username"]},
    "password": {"dev": ["Password", "Passcode"]},
    # VendorBooks
    "bill_ref": {"dev": ["Entry ID", "Voucher ID", "Record ID"]},
    "vendor": {"dev": ["Supplier", "Vendor name", "Party name"]},
    "bill_no": {"dev": ["Invoice no.", "Supplier invoice number", "Bill #"]},
    "bill_date": {"dev": ["Invoice date", "Date of invoice", "Bill dated"]},
    "due_date": {"dev": ["Payment due", "Pay by", "Due on"]},
    "po_no": {"dev": ["Purchase order", "PO ref", "Purchase order no."]},
    "taxable_amount": {"dev": ["Amount before tax", "Net amount", "Taxable value"]},
    "gst_amount": {"dev": ["GST", "Tax amount", "Total GST"]},
    "total_amount": {"dev": ["Invoice total", "Grand total", "Amount payable"]},
    "cost_centre": {"dev": ["Cost center", "Charge to", "Business unit"]},
    "status": {"dev": ["Status", "State", "Current status"]},
    # ShipDesk
    "tracking_no": {"dev": ["AWB no.", "Tracking ID", "Waybill number"]},
    "order_no": {"dev": ["Order ID", "Order ref", "Order #"]},
    "city": {"dev": ["Delivery city", "Ship to", "City"]},
    "promised_date": {"dev": ["Expected by", "Promised delivery", "EDD"]},
    "order_value": {"dev": ["Order amount", "Value of goods", "Order total"]},
    "claim_ref": {"dev": ["Claim no.", "Claim reference", "Case ID"]},
    "claim_type": {"dev": ["Reason for claim", "Issue type", "Claim reason"]},
    "claim_amount": {"dev": ["Amount claimed", "Compensation amount", "Claim value"]},
    "contact_email": {"dev": ["Email for updates", "Your email", "Email address"]},
    "description": {"dev": ["Details", "What happened?", "Remarks"]},
    # PeopleHub
    "employee_ref": {"dev": ["Employee code", "Staff ID", "Emp ID"]},
    "full_name": {"dev": ["Employee name", "Name", "Legal name"]},
    "personal_email": {"dev": ["Email ID", "Email (personal)", "Private email"]},
    "mobile": {"dev": ["Phone", "Contact number", "Mobile no."]},
    "date_of_birth": {"dev": ["DOB", "Birth date", "Born on"]},
    "joining_date": {"dev": ["Start date", "Date of joining", "DOJ"]},
    "department": {"dev": ["Team", "Dept.", "Function"]},
    "designation": {"dev": ["Job title", "Role", "Position"]},
    "employment_type": {"dev": ["Contract type", "Type of employment", "Worker type"]},
    "monthly_salary": {"dev": ["Monthly pay", "Gross salary (per month)", "Salary"]},
    # PayDesk
    "payee": {"dev": ["Beneficiary", "Pay to", "Payee name"]},
    "account_no": {"dev": ["A/c no.", "Bank account", "Account no."]},
    "ifsc": {"dev": ["IFSC code", "Bank code", "IFSC"]},
    "payment_ref": {"dev": ["Transfer ID", "Payment no.", "Transaction ID"]},
    "invoice_ref": {"dev": ["Against invoice", "Invoice no.", "Bill reference"]},
    "amount": {"dev": ["Payment amount", "Amount to pay", "Transfer amount"]},
    "payment_date": {"dev": ["Pay on", "Transfer date", "Date of payment"]},
    "payment_method": {"dev": ["Transfer mode", "Mode of payment", "Pay via"]},
    # Navigation
    "nav.bills": {"dev": ["All bills", "Invoices", "Bill register"]},
    "nav.new_bill": {"dev": ["Add invoice", "Record a bill", "Enter bill"]},
    "nav.shipments": {"dev": ["All shipments", "Parcels", "Track orders"]},
    "nav.claims": {"dev": ["My claims", "Claim history", "Claims raised"]},
    "nav.new_claim": {"dev": ["Raise a claim", "File claim", "Report an issue"]},
    "nav.employees": {"dev": ["Staff", "People", "Employee directory"]},
    "nav.new_employee": {"dev": ["Onboard someone", "New hire", "Add staff"]},
    "nav.payees": {"dev": ["Beneficiaries", "Saved payees", "Payee list"]},
    "nav.payments": {"dev": ["Payment history", "Transfers", "All payments"]},
    "nav.new_payment": {"dev": ["Make a payment", "Pay a vendor", "New transfer"]},
    # Buttons
    "button.new_bill": {"dev": ["Post invoice", "Save & submit", "Submit"]},
    "button.new_claim": {"dev": ["Submit claim", "Raise claim", "Send"]},
    "button.new_employee": {"dev": ["Add employee", "Finish onboarding", "Save employee"]},
    "button.new_payment": {"dev": ["Pay now", "Transfer funds", "Confirm payment"]},
    "button.login": {"dev": ["Log in", "Sign in", "Continue"]},
    "button.next_step": {"dev": ["Next", "Continue", "Next step"]},
    "button.next_page": {"dev": ["Next", "›", "Older"]},
    "button.confirm": {"dev": ["Yes, submit", "Confirm", "OK"]},
    "button.dismiss": {"dev": ["Close", "Got it", "Not now"]},
}
