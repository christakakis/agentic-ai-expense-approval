<div align="center">

# 🧾 Expense Claim Approval Workflow

**A multi-agent LLM pipeline that reads employee expense claims and decides whether to approve, reject, ask for more information or send them to a human.**

![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![OpenAI](https://img.shields.io/badge/LLM-OpenAI-412991?logo=openai&logoColor=white)
![Tests](https://img.shields.io/badge/tests-62%20passing-2ea44f?logo=pytest&logoColor=white)
![Docker](https://img.shields.io/badge/docker-ready-2496ED?logo=docker&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-blue)

<img src="docs/images/single-claim.png" alt="Single-claim assessment in the Streamlit app" width="850">

</div>

---

## Overview

Finance teams spend a lot of time on routine expense claims: a taxi ride, a hotel
night, a team lunch. Most are fine. Some are missing a receipt, some break policy,
a few are duplicates or look suspicious.

This project automates that first pass for **Harborline Consulting**, a fictional
consulting firm. Four specialised LLM agents each answer one narrow question. A
deterministic orchestrator then validates their answers and turns them into one
auditable decision. **The LLMs gather evidence; plain Python code makes the decision.**

Every decision comes with:

- a **status**: `auto_approved`, `rejected`, `needs_more_info`, `escalated_human_review` or `error`
- machine-readable **reasons**, such as `DUPLICATE_CLAIM` or `RISK_ABOVE_THRESHOLD`
- the **routing plan**: which agents ran or were skipped, and which rule decided that
- every **rejected agent response**, with a validation code
- a step-by-step **execution trace**

## Features

| | |
|---|---|
| 🤖 **Four focused agents** | Intake (field extraction), Policy (rule compliance), Risk (fraud scoring), Duplicate (batch comparison) |
| 🛡️ **Untrusted-output validation** | Every LLM reply is type- and range-checked: wrong claim IDs, NaN or out-of-range scores, negative amounts and malformed JSON are all rejected |
| 🔁 **Retries with sessions** | Configurable `max_retries`; each attempt passes its index so a backend can vary its behaviour |
| 🧭 **Declarative routing** | JSON rules (`all` / `any`, `amount_lte`, `vendor_trusted`, ...) decide when optional agents run, so a cheap trusted taxi ride skips the risk check |
| 📦 **Batch processing** | Claims are processed in order, and each one is checked for duplicates against the claims before it |
| 🧯 **Graceful degradation** | A failing agent never crashes the run: missing evidence escalates to a human (`PARTIAL_EVIDENCE`), and one bad claim never stops a batch |
| 🔌 **Pluggable LLM backend** | Live OpenAI, or a deterministic scripted mock so the demo, tests and Docker image run with **no API key** |
| 🖥️ **Two interfaces** | A Streamlit dashboard that explains every decision in plain language, and a command-line tool |

## Architecture

```mermaid
flowchart LR
    A[Raw claim<br/>note + receipt] --> I[Intake agent]
    I -->|parsed claim| P[Policy agent]
    P --> R{Routing rules}
    R -->|run / skip| K[Risk agent]
    R -->|run / skip| D[Duplicate agent]
    B[(Earlier claims<br/>in the batch)] -.-> D
    I & P & K & D --> V[Validation<br/>and retries]
    V --> DE{Decision engine}
    DE --> O1[✅ auto_approved]
    DE --> O2[⛔ rejected]
    DE --> O3[📝 needs_more_info]
    DE --> O4[🧑‍💼 escalated_human_review]
```

### Decision priority

The decision engine checks these conditions in order, and the first match wins:

| # | Condition | Status |
|---|-----------|--------|
| 1 | A required field (`amount`, `vendor`, `category`, `receipt`, `date`) is missing | `needs_more_info` |
| 2 | The duplicate agent finds a match | `rejected` |
| 3 | The policy agent reports a violation | `rejected` |
| 4 | Policy is ambiguous, evidence is partial, risk ≥ threshold, or amount > auto-approve limit | `escalated_human_review` |
| 5 | Otherwise | `auto_approved` |

Assumptions, tradeoffs and the routing rule reference are in **[docs/DESIGN.md](docs/DESIGN.md)**.

## Quick start

```bash
git clone https://github.com/<your-username>/expense-claim-workflow.git
cd expense-claim-workflow

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

### Run the dashboard

```bash
streamlit run app.py
```

Open http://localhost:8501. Each claim is shown next to its receipt, with the decision in plain
language and a step-by-step account of what every agent found. The batch view adds a ruled
ledger with totals. Without an API key the app uses the **scripted mock
backend**, so you can explore every scenario offline. To use a real model:

```bash
export OPENAI_API_KEY=sk-...       # Windows PowerShell: $env:OPENAI_API_KEY="sk-..."
export OPENAI_MODEL=gpt-4o-mini    # optional
streamlit run app.py
```

<div align="center">
<img src="docs/images/batch.png" alt="Batch processing view" width="850">
</div>

### Run from the command line

```bash
python -m src.cli                         # process the whole batch
python -m src.cli --claim-id C-1007       # one claim, no batch context
python -m src.cli --json > decisions.json # full decisions, routing and traces
python -m src.cli --backend openai --risk-threshold 0.6 --max-retries 2
```

```text
CLAIM    STATUS                       AMOUNT  POLICY     RISK  REASONS
C-1001   auto_approved                 38.40  compliant     -  -
C-1002   auto_approved                412.00  compliant  0.15  -
C-1003   escalated_human_review     1,240.00  compliant  0.35  AMOUNT_ABOVE_AUTO_LIMIT
C-1004   needs_more_info               64.00  violation  0.20  MISSING_REQUIRED_FIELDS
C-1005   rejected                      38.40  compliant     -  DUPLICATE_CLAIM
C-1006   rejected                     186.50  violation  0.40  POLICY_VIOLATION
C-1007   escalated_human_review       480.00  ambiguous  0.86  POLICY_AMBIGUOUS, RISK_ABOVE_THRESHOLD
C-1008   auto_approved                349.00  compliant  0.10  -
C-1009   escalated_human_review       144.00  compliant     -  PARTIAL_EVIDENCE
C-1010   auto_approved                289.00  compliant  0.10  -
```

### Run with Docker

```bash
docker build -t expense-claim-workflow .
docker run -p 8501:8501 expense-claim-workflow                    # mock backend
docker run -p 8501:8501 --env-file .env expense-claim-workflow    # OpenAI (see .env.example)
```

## Sample scenarios

The bundled claims in [`data/claims.jsonl`](data/claims.jsonl) are designed so the
mock backend exercises every path through the workflow:

| Claim | Scenario | What it shows |
|-------|----------|---------------|
| C-1001 | $38 Uber ride | Trusted vendor under the exempt limit, so **risk is skipped** |
| C-1002 | Two hotel nights | Clean auto-approval with every agent run |
| C-1003 | $1,240 client dinner | Compliant, but **above the auto-approve limit** |
| C-1004 | Team lunch, receipt lost | **Missing fields** take priority over the policy violation |
| C-1005 | The C-1001 ride resubmitted | **Duplicate** caught in batch mode only |
| C-1006 | Team bar tab | **Policy violation** (alcohol without a client) |
| C-1007 | Gift cards bought late at night | **Ambiguous policy** and **high risk** together |
| C-1008 | Conference ticket | Policy agent replies with prose, then **recovers on retry**; risk replies in a fenced code block |
| C-1009 | Software licence | Risk agent **unavailable**, so the claim escalates with partial evidence |
| C-1010 | Flight | Risk agent returns the **wrong claim ID**, which is rejected and retried |

The scripted replies live in [`data/mock_responses.json`](data/mock_responses.json),
so you can add your own scenarios without touching code.

## Configuration

| Setting | Default | Meaning |
|---------|---------|---------|
| `auto_approve_limit` | `500.0` | Amounts strictly above this go to human review |
| `risk_threshold` | `0.7` | Risk scores at or above this go to human review |
| `risk_exempt_limit` | `100.0` | Trusted-vendor claims up to this amount skip the risk agent |
| `max_retries` | `1` | Extra attempts after a failed or invalid agent reply |
| `OPENAI_API_KEY` | – | Turns on the live backend |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model used by the live backend |

Policy rules are in [`data/policy_rules.json`](data/policy_rules.json), trusted
vendors in [`data/vendors.json`](data/vendors.json), and agent prompts in [`prompts/`](prompts/).

## Project structure

```text
expense-claim-workflow/
├── app.py                    # Streamlit dashboard (single claim + batch)
├── ui/
│   ├── components.py         # HTML builders: receipt slip, verdict, agent trail, ledger
│   └── styles.css            # Ledger-pad visual style
├── .streamlit/config.toml    # Theme: colours, fonts, radii
├── src/
│   ├── workflow.py           # Orchestrator: validation, retries, decision engine, batches
│   ├── routing.py            # Declarative routing rule evaluator
│   ├── models.py             # Dataclasses and enums (statuses, reasons, findings)
│   ├── llm.py                # OpenAI client, scripted mock client, backend selection
│   ├── factory.py            # Data loading and workflow wiring shared by UI and CLI
│   ├── cli.py                # Command-line runner
│   └── agents/
│       ├── base.py           # LLM call, fence stripping, JSON parsing
│       ├── intake_agent.py
│       ├── policy_agent.py
│       ├── risk_agent.py
│       └── duplicate_agent.py
├── prompts/                  # One prompt template per agent
├── data/                     # Sample claims, policy rules, trusted vendors, mock replies
├── tests/                    # pytest suite
├── docs/                     # Design notes and screenshots
├── Dockerfile
├── requirements.txt          # Runtime dependencies
└── requirements-dev.txt      # + pytest
```

## Testing

```bash
pytest
```

The suite has **62 tests** and runs in under a second with no network access. It covers:

- **Decision priority**: every status and how reasons combine
- **Threshold edges**: risk at exactly 0.7, amounts at exactly the limit
- **Validation**: wrong claim IDs, NaN, infinite, negative, string and boolean values
- **Retries**: session indices, `max_retries=0`, an agent missing from the registry
- **Routing**: every operator, `all` / `any`, unknown operators, missing config values
- **Batches**: duplicate context building, recovering from unexpected errors
- **End to end**: the full sample batch and the CLI
- **Interface text**: plain-language reasons, agent step summaries, HTML escaping and ledger totals

## Design highlights

- **LLMs as evidence, not judges.** Agents return structured findings, and a small
  deterministic function makes the final call. That keeps decisions explainable,
  testable and stable when a prompt or model changes.
- **Treat model output as untrusted input.** Every finding is validated before use,
  and each rejected reply is recorded with a reason code for auditing.
- **Fail toward a human, not toward approval.** Missing or invalid evidence never
  auto-approves a claim; it escalates with `PARTIAL_EVIDENCE`.
- **Configuration over code.** Thresholds, routing rules, policy rules and trusted
  vendors are data, so the business can change them without a deploy.

## Roadmap

- [ ] Run independent agents (risk, duplicate) concurrently to cut latency
- [ ] Persistent, idempotent claim storage, so duplicate checks span batches
- [ ] Structured logging, metrics, timeouts and exponential backoff
- [ ] Schema validation for routing and policy rules at start-up
- [ ] Evaluation set with labelled claims to compare prompts and models

## License

Released under the [MIT License](LICENSE).
