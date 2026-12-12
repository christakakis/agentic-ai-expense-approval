# Design notes

This document records the assumptions, tradeoffs and known limits behind the
workflow. For an overview and setup instructions, see the [README](../README.md).

## Pipeline

Every claim goes through the same steps, in this order:

1. **Intake** extracts `amount`, `vendor`, `category`, `date` and `receipt_present`
   from the free-text note and the receipt.
2. **Policy** checks the parsed claim against `data/policy_rules.json` and returns
   `compliant`, `violation` or `ambiguous`.
3. **Routing** evaluates the declarative rules for the optional agents.
4. **Risk** scores fraud or error likelihood from 0 to 1, unless routing skips it.
5. **Duplicate** compares the claim with earlier claims in the batch, unless routing skips it.
6. **Decision** combines the validated findings into one status.

## Decision priority

The first matching row wins:

| # | Condition | Status | Reason |
|---|-----------|--------|--------|
| 1 | A required field is missing | `needs_more_info` | `MISSING_REQUIRED_FIELDS` |
| 2 | Duplicate agent reports a duplicate | `rejected` | `DUPLICATE_CLAIM` |
| 3 | Policy result is `violation` | `rejected` | `POLICY_VIOLATION` |
| 4 | Any escalation reason below | `escalated_human_review` | all that apply |
| 5 | Otherwise | `auto_approved` | none |

Escalation reasons accumulate: `POLICY_AMBIGUOUS`, `PARTIAL_EVIDENCE` (an agent
that should have run gave no valid result), `RISK_ABOVE_THRESHOLD` and
`AMOUNT_ABOVE_AUTO_LIMIT`.

## Assumptions

- `max_retries` counts additional attempts after the first call. Each attempt passes
  its zero-based index as `session`.
- The duplicate agent compares a claim with the earlier claims of the same
  `process_batch` call that parsed successfully, including claims that were rejected
  or escalated. The first claim has no batch context, so its duplicate check is skipped.
- An agent result with the wrong type, wrong claim ID, malformed fields or invalid
  numbers is not trusted. Each failed attempt is recorded as a rejected response.
- A missing or invalid intake result leaves the amount and missing fields unknown.
  This sends the claim to human review through `PARTIAL_EVIDENCE`, unless a
  higher-priority decision applies. Policy still runs, with a placeholder parsed claim.
- A risk score at or above `risk_threshold` is high. An amount strictly above
  `auto_approve_limit` exceeds the limit.

## Tradeoffs and failure modes

- Agent calls run in sequence, even after an earlier finding has settled the
  outcome, so the trace always shows every planned step. This costs latency and tokens.
- An unexpected error produces an `error` decision for that claim, and the rest of
  the batch continues. A claim whose intake never produced valid data is not added
  to the duplicate context.
- Invalid responses are retried. An agent that is missing from the registry is
  recorded as unavailable at once, because retrying cannot fix a missing agent.
- An unknown routing operator is traced, and the affected agent runs, which is the
  safe default.
- Batch context lives in memory and is not shared between calls.

## Routing rules

Rules for the optional agents (`risk`, `duplicate`) are plain data, so they can be
changed without code changes. A rule has `skip_when` and/or `run_when`; conditions
combine with `all` / `any`.

| Operator | Matches when |
|----------|--------------|
| `amount_lte` / `amount_gt` | amount is `<=` / `>` `value` (a number or `{"config": "<setting>"}`) |
| `vendor_trusted` | vendor is listed in `data/vendors.json` |
| `category_in` | category is in `values` |
| `batch_context_present` | earlier claims are available |

## What a production version would need

- Durable, idempotent storage for claims and batches, with concurrency control for
  duplicate detection.
- Structured logs, metrics, timeouts and bounded backoff for transient agent failures.
- Versioned, validated routing rules and agent schemas, checked before a batch runs.
- Access controls and retention limits for receipts and employee data.
- Integration tests against recorded LLM responses and policy edge cases.
