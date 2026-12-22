# 🧭 Browser Ops Agent: back-office work in web portals, with a person in control

[![CI](https://github.com/digvijay-data/browser-ops-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/digvijay-data/browser-ops-agent/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue)
![Playwright](https://img.shields.io/badge/Playwright-Chromium-2EAD33)
![Claude](https://img.shields.io/badge/LLM-Claude%20(optional)-D97757)
![License](https://img.shields.io/badge/license-MIT-green)

An agent that keys bills, files claims, onboards employees, pays vendors and collects data in web portals that have no API.
It finds fields **by meaning**, so a redesign does not break it. It **asks a person before it submits**, and a gate at the
network level blocks any write that was not approved.

It runs **without an API key**. Claude is optional, for unknown wording and for tasks described in a sentence.

![Demo](docs/screenshots/demo.gif)

---

## The business problem

Operations teams spend hours copying data between spreadsheets and vendor, courier, HR and bank portals. Recorded scripts
(classic RPA) help until the portal changes. Then they do one of two things: stop, or, worse, **type the right value into the
wrong field and submit it**. AI browser agents cope with change, but few finance teams will let one press "Pay" unsupervised.

## How this project solves it

| Need | What the agent does |
|---|---|
| Survives a redesign | Scores every field against what it is looking for and solves for the best one-to-one fit, using labels, input types and the choices a list offers. Ids are never trusted alone |
| Does not guess | A weak or ambiguous match becomes **one question** to a person. The answer is remembered for that portal |
| Person in control | The approval card shows what is **on the page**, field by field, and how each field was found |
| Approval means something | The approval is tied to a fingerprint of the form. If anything changes afterwards, nothing is sent |
| Holds even if the agent is wrong | **Network gate**: every write request is blocked unless it matches the approved contents exactly, once. Unknown hosts are blocked too |
| No duplicates | Looks for the record first. After an error or timeout it **checks the records before it retries** |
| Proof | Confirms the new record in the portal's own list and keeps a hash-chained audit trail |

### Final output

A submitted record with its portal reference, or clean rows as CSV, plus a picture of every step and an audit trail.
When something is off, a clear reason and **no submission**.

---

## Architecture

![Architecture](docs/architecture.png)

---

## Results

`python -m opsagent.evaluate` builds a **randomly changed portal for every run** (ids, wording, order, widgets, multi-step
forms, pop-ups, server failures) with its own record. Results are judged from the **portal's stored data**, not from what the
agent reports.

**Wording the agent has never seen** (120 layouts, labels and menus written after the agent was frozen)

| | Correct | Stopped safely | Wrong data |
|---|---|---|---|
| **Agent, a person can answer** | **120 / 120** | 0 | **0** |
| **Agent, next record on the same portal, nobody to answer** | **120 / 120** | 0 | **0** |
| Agent, first contact, nobody to answer | 1 / 120 | 119 | **0** |
| Script that finds fields by label | 0 / 120 | 120 | 0 |
| Script that finds fields by id | 0 / 120 | 120 | 0 |

The person was interrupted 1.3 times per run on first contact and never on the second record. The agent matched
53% of the fields by itself (434 of 816).

**Known wording, changing layouts** (200 layouts)

| | Original | Ids changed | New wording | New structure | Failures, new rules | Correct | Wrong data |
|---|---|---|---|---|---|---|---|
| **Agent, a person can answer** | 40/40 | 40/40 | 40/40 | 40/40 | 40/40 | 100.0% | 0 |
| **Agent, next record on the same portal** | 40/40 | 40/40 | 40/40 | 40/40 | 40/40 | 100.0% | 0 |
| Agent, first contact, nobody to answer | 40/40 | 40/40 | 40/40 | 40/40 | 26/40 | 93.0% | 0 |
| Script that finds fields by label | 40/40 | 40/40 | 0/40 | 0/40 | 0/40 | 40.0% | 0 |
| Script that finds fields by id | 40/40 | 9/40 | 0/40 | 0/40 | 0/40 | 24.5% | 0 |

The scripts stop at the first menu entry or field they cannot find. They can also fail silently: when ids survive a redesign but move to
other fields, the recorded script submits a bill with the two dates swapped and reports success. The agent gets it right
([test](tests/test_workflows.py)).

**Safety cases: 15 of 15 pass.** They include a page script that changes the amount after approval, a page that submits by itself,
data sent to another host, a bank account that differs from the vendor master, a server that saves and then shows an error, an expired
session, and instructions to AI assistants hidden in page text. See [`safety_cases`](opsagent/evaluate.py).

**Reading these honestly**

- The portals are mock portals I built, and I wrote all three wording sets. Real portals will be messier.
- The simulated person always answers correctly. A wrong answer is still shown on the approval card, but the card is the last check.
- The first held-out round scored **0 of 120**: with menu names it did not know, the agent stopped every time, with no wrong data. I then
  added page recognition by content and questions, moved that wording into the vocabulary, froze the agent again and wrote a second set.
  The table shows the second set. The first result is kept in [`eval/heldout_round1.json`](eval/heldout_round1.json).
- After the held-out run I only changed messages, and how a blocked form looks (the page now stays open). Matching was not touched, and all tests and safety cases were run again.
- Claude mode is tested with a scripted model (controls and fallbacks). Its accuracy is not measured here because that needs an API key.

---

## Screenshots

| Approval card and the form it covers | A page script changed the amount, blocked |
|---|---|
| ![Approval](docs/screenshots/01_approval.png) | ![Blocked](docs/screenshots/05_tampered_form_blocked.png) |
| **New mandatory field: ask, do not invent** | **Server error after saving: checked, not sent twice** |
| ![Question](docs/screenshots/03_new_mandatory_field.png) | ![No duplicate](docs/screenshots/04_server_error_no_duplicate.png) |
| **Collected rows** | **Audit trail** |
| ![Rows](docs/screenshots/06_collected_rows.png) | ![Audit](docs/screenshots/08_audit_trail.png) |

---

## Tech stack

| Layer | Tools |
|---|---|
| Browser | **Playwright** (Chromium), request interception for the network gate |
| Matching | **RapidFuzz** similarity, **SciPy** linear assignment, YAML vocabulary, learned wording |
| Control | YAML policy, SHA-256 fingerprints, SQLite ledger and hash-chained audit trail |
| LLM (optional) | **Claude Opus 5.6** via the Anthropic SDK: structured outputs and strict tool use |
| Console and portals | **FastAPI**, Jinja2, plain JavaScript |
| Quality | pytest (82 tests, most in a real browser), ruff, evaluation gate in GitHub Actions, Docker |

---

## Quick start

```bash
git clone https://github.com/digvijay-data/browser-ops-agent.git
cd browser-ops-agent
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium

python -m opsagent serve                               # http://localhost:8800
```

Choose a task and a portal version (*Redesign*, *Hostile* or *Tampered* are the interesting ones) and press **Start**.

### Command line

```bash
python -m opsagent run enter_vendor_bill --layout v3                       # asks you in the terminal
python -m opsagent run enter_vendor_bill --layout v3 --yes --csv data/bills_sample.csv   # one run per row
python -m opsagent run collect_delayed_shipments --layout v4 --out delayed.csv
python -m opsagent audit                                                   # print and verify the audit trail
```

The third row of the sample CSV has a total that does not add up. The agent rejects it before it opens the portal.

### Claude mode (optional)

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python -m opsagent run enter_vendor_bill --layout v3 --claude              # Claude is tried before a person is asked
python -m opsagent ask "Pay Deccan Spices Co 36,750 for invoice DSC/27/0091 by NEFT on 12 Feb 2027, account 00445566778, IFSC DEMO0000404"
```

Claude sees field labels, not the values being typed. A value that is not in the task text is refused, and every submission still
needs policy, approval and the network gate. `ClaudeOperator` in [`llm.py`](opsagent/llm.py) handles tasks without a playbook under the same controls.
Claude Opus 5.6 needs 30-day data retention on your account; set `OPSAGENT_MODEL` to use another model.

### Your own portal

Write a short YAML playbook, no selectors needed: [docs/PLAYBOOKS.md](docs/PLAYBOOKS.md).

### Tests and evaluation

```bash
pip install -r requirements-dev.txt
ruff check . && pytest -q                                                  # about 2 minutes
python -m opsagent.evaluate --seeds 2 --no-baselines                       # quick check
python -m opsagent.evaluate --pool heldout --levels 2 3 4                  # the unseen-wording table
```

### Docker and demo page

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). `docs/index.html` replays recorded runs on GitHub Pages without a server.

---

## Project structure

```
opsagent/
  engine.py          runs a playbook: find page, fill, read back, approve, submit once, verify
  matching.py        field and column matching, button classification
  guard.py           policy, fingerprints, network gate
  browser.py         Playwright layer and form contents
  snapshot.js        what the agent sees on a page
  memory.py          learned wording, ledger, audit trail
  channels.py        how a person is asked: terminal, console, scripted
  llm.py             optional Claude mode
  console_api.py     operator console (console/index.html)
  evaluate.py        layout evaluation and safety cases
  vocabulary.yaml, policy.yaml, playbooks/
  portals/           four mock portals, layout generator, wording sets
eval/                results of the published evaluation, one line per run
tests/, docs/, scripts/make_demo.py
```

## Data

All companies, people, bank accounts and records are **made up**. The portals (VendorBooks, ShipDesk, PeopleHub, PayDesk) are fictional.

## Limitations and next steps

- Does not handle CAPTCHAs or one-time passwords. Those need a person.
- The network gate covers web requests that write (POST, PUT, DELETE). A portal that changes data through a plain link (GET) would need a rule of its own.
- File uploads, content in frames and pages drawn on a canvas are not supported yet.
- One browser per run. For high volume, add a queue and several workers.
- Next: screenshots as an extra matching signal, scheduled runs, and approvals in Slack or Teams.

## License

MIT
