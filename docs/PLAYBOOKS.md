# Writing a playbook for your portal

A playbook says what to do in business terms. It has no selectors, no URLs and no button names.

```yaml
id: enter_vendor_bill
title: Enter a vendor bill
summary: Keys a vendor bill into the accounts portal and submits it after approval.
portal: vendorbooks              # memory (learned wording, selectors) is kept per portal
inputs:                          # names come from opsagent/vocabulary.yaml, values are defaults or samples
  vendor: Chandra Dairy Supplies
  bill_no: CDS/27/0148
  total_amount: "50925.00"
key: [vendor, bill_no]           # what makes this record unique, used to prevent duplicates
amount: total_amount             # the figure that policy.yaml looks at
checks:                          # run before a browser is opened
  - {sum: [taxable_amount, gst_amount], equals: total_amount}
steps:
  - ensure_absent: {page: bills, where: [vendor, bill_no]}
  - fill: {page: new_bill}
  - submit: {page: bills, where: [vendor, bill_no, total_amount], reference: 'BILL-\d+'}
```

| Step | What it does |
|---|---|
| `ensure_absent` | Reads the whole list and stops if the record is already there |
| `confirm_record` | Finds one record and stops the task if the expected values differ (bank account check) |
| `fill` | Fills the form, across several screens if needed, and reads every value back |
| `submit` | Policy, approval, one permitted request, then proof in the list |
| `collect` | Reads all pages of a list into typed rows, checks the count, never writes |

## Add a field or a page

Add the name and the wording you know to `opsagent/vocabulary.yaml`. You do not need every variant. When the agent meets
wording it does not know, it asks once and keeps the answer for that portal.

## Run it

```bash
export OPSAGENT_USERNAME=... OPSAGENT_PASSWORD=...
opsagent run --playbook my_playbook.yaml --url https://portal.example.com/ --csv bills.csv --show
```

Use `--allow-host cdn.example.com` when the portal loads scripts from another host. Every other host stays blocked.
Only automate portals that you are allowed to automate, and check their terms first. The agent does not solve CAPTCHAs or
one-time passwords.
