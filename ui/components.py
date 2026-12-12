"""HTML builders for the Streamlit app.

Pure functions: they take workflow objects and return escaped HTML strings, so
they can be tested without Streamlit. app.py renders them with st.html.
"""

from datetime import datetime
from html import escape
from pathlib import Path

CSS = Path(__file__).with_name("styles.css").read_text(encoding="utf-8")

# status -> (label, glyph, css modifier); the label always carries the meaning, colour only reinforces it
STATUS = {
    "auto_approved": ("Auto-approved", "✓", "approved"),
    "rejected": ("Rejected", "✕", "rejected"),
    "escalated_human_review": ("Sent for human review", "↑", "escalated"),
    "needs_more_info": ("Needs more information", "?", "info"),
    "error": ("Could not be processed", "!", "error"),
}

AGENTS = (
    ("intake", "Intake", "reads the note and receipt"),
    ("policy", "Policy", "checks the expense policy"),
    ("risk", "Risk", "scores the chance of fraud or error"),
    ("duplicate", "Duplicate", "compares with earlier claims"),
)

REASONS = {
    "MISSING_REQUIRED_FIELDS": lambda d, c: f"Missing {_join(d.missing_fields)}. Ask the employee to resubmit.",
    "DUPLICATE_CLAIM": lambda d, c: "Repeats a claim earlier in this batch.",
    "POLICY_VIOLATION": lambda d, c: "Breaks the expense policy.",
    "POLICY_AMBIGUOUS": lambda d, c: "The policy check needs a person to decide.",
    "PARTIAL_EVIDENCE": lambda d, c: "At least one check gave no usable answer.",
    "RISK_ABOVE_THRESHOLD": lambda d, c: f"Risk score {d.risk_score:.2f} is at or above the {c['risk_threshold']:.2f} limit.",
    "AMOUNT_ABOVE_AUTO_LIMIT": lambda d, c: f"{money(d.amount)} is over the {money(c['auto_approve_limit'])} auto-approval limit.",
}

SHORT_REASONS = {
    "MISSING_REQUIRED_FIELDS": "Missing details",
    "DUPLICATE_CLAIM": "Duplicate",
    "POLICY_VIOLATION": "Policy breach",
    "POLICY_AMBIGUOUS": "Policy unclear",
    "PARTIAL_EVIDENCE": "Incomplete checks",
    "RISK_ABOVE_THRESHOLD": "High risk",
    "AMOUNT_ABOVE_AUTO_LIMIT": "Over limit",
}

FAILURES = {
    "WRONG_CLAIM_ID": "answered about a different claim",
    "RISK_SCORE_OUT_OF_RANGE": "gave a score outside 0 to 1",
    "NAN_RISK_SCORE": "gave a score that was not a number",
    "INVALID_RESPONSE": "returned fields of the wrong type",
}

OPS = {
    "vendor_trusted": "trusted vendor",
    "amount_lte": "amount within the exempt limit",
    "amount_gt": "amount above the set limit",
    "category_in": "listed category",
    "batch_context_present": "earlier claims in the batch",
}


def money(value):
    return "–" if value is None else f"${value:,.2f}"


def _join(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _date(iso):
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%d %b %Y").lstrip("0")
    except (AttributeError, ValueError):
        return None


def reason_sentences(decision, config):
    """Plain-language explanation of a decision, one sentence per reason."""
    sentences = [REASONS[r](decision, config) if r in REASONS else r for r in decision.reasons]
    if not sentences and decision.status == "auto_approved":
        sentences = ["Every check passed and the amount is within the limit."]
    if not sentences and decision.status == "error":
        sentences = ["The workflow stopped on an unexpected error. See the technical details."]
    return sentences


def _conditions(node):
    if "all" in node or "any" in node:
        return [op for child in node.get("all", node.get("any", [])) for op in _conditions(child)]
    return [OPS.get(node.get("op"), str(node.get("op")))]


def _skip_note(route):
    rule = route.get("rule") or {}
    if "skip_when" in rule:
        return "Skipped: " + _join(_conditions(rule["skip_when"])) + "."
    if "run_when" in rule:
        return "Skipped: runs only with " + _join(_conditions(rule["run_when"])) + "."
    return "Skipped by a routing rule."


def _failure(event):
    if event.status == "rejected":
        return FAILURES.get(event.detail, "gave an unusable answer")
    if event.detail == "agent not configured":
        return "is not configured"
    return "replied with text that was not JSON" if "malformed" in (event.detail or "") else "did not respond"


def agent_steps(decision):
    """Summarise what each agent did: state (done/skipped/failed), a note and its result."""
    routing = {r["agent"]: r for r in decision.routing}
    steps = []
    for key, name, job in AGENTS:
        route = routing.get(key, {"action": "run"})
        attempts = [t for t in decision.trace if t.step == key and t.status in ("success", "rejected", "unavailable")]
        problems = list(dict.fromkeys(_failure(t) for t in attempts if t.status != "success"))
        tries = f"{len(attempts)} {'try' if len(attempts) == 1 else 'tries'}"
        if route["action"] == "skip":
            state, note = "skipped", _skip_note(route)
        elif attempts and attempts[-1].status == "success":
            state = "done"
            note = "" if len(attempts) == 1 else f"Done on try {len(attempts)}. Earlier it {_join(problems)}."
        else:
            state, note = "failed", f"No usable answer after {tries}. It {_join(problems) if problems else 'did not run'}."
        steps.append({"key": key, "name": name, "job": job, "state": state, "note": note,
                      "result": _result(key, state, decision)})
    return steps


def _result(key, state, decision):
    if state != "done":
        return ""
    if key == "intake":
        return money(decision.amount)
    if key == "policy":
        return (decision.policy_result or "").capitalize()
    if key == "risk":
        return f"{decision.risk_score:.2f}"
    return "Match found" if "DUPLICATE_CLAIM" in decision.reasons else "No match"


# --- HTML -------------------------------------------------------------------

def header():
    return (
        '<header class="hl-head">'
        '<p class="hl-brand">Harborline Consulting</p>'
        '<h1 class="hl-head__title">Expense claim review</h1>'
        '<p class="hl-head__lede">Four AI agents read each claim and report what they find. '
        'Fixed rules then make the decision, so every outcome can be explained.</p>'
        "</header>"
    )


def claim_slip(record):
    """The employee's note above the receipt, drawn as a printed slip."""
    when = _date(record.get("submitted_at"))
    by = f"Submitted by {escape(record['employee_id'])}" + (f" on {when}" if when else "")
    html = (
        '<figure class="hl-note">'
        f'<blockquote class="hl-note__text">{escape(record["submitted_text"])}</blockquote>'
        f'<figcaption class="hl-note__by">{by}</figcaption></figure>'
    )
    receipt = record.get("receipt_text")
    if not receipt:
        return html + '<div class="hl-slip hl-slip--empty" role="note">No receipt attached.</div>'
    lines, total = [], ""
    for i, part in enumerate(p.strip() for p in receipt.split("|")):
        if part.lower().startswith("total") and ":" in part:
            label, value = part.split(":", 1)
            total = (f'<p class="hl-slip__total"><span>{escape(label.strip())}</span>'
                     f"<span>{escape(value.strip())}</span></p>")
        else:
            cls = "hl-slip__line hl-slip__line--head" if i == 0 else "hl-slip__line"
            lines.append(f'<p class="{cls}">{escape(part)}</p>')
    return (html + f'<div class="hl-slip-wrap"><div class="hl-slip" role="figure" '
            f'aria-label="Receipt for claim {escape(record["claim_id"])}">{"".join(lines)}{total}</div></div>')


def verdict(decision, config):
    label, glyph, mod = STATUS.get(decision.status, (decision.status, "", "error"))
    sentences = reason_sentences(decision, config)
    list_cls = "hl-verdict__reasons" + (" hl-verdict__reasons--plain" if len(sentences) == 1 else "")
    items = "".join(f"<li>{escape(s)}</li>" for s in sentences)
    amount = f'<p class="hl-verdict__amount">{money(decision.amount)} claimed</p>' if decision.amount is not None else ""
    return (
        f'<section class="hl-verdict hl-s-{mod}" aria-label="Decision for claim {escape(decision.claim_id)}">'
        f'<h2 class="hl-verdict__status"><span class="hl-verdict__glyph" aria-hidden="true">{glyph}</span>{label}</h2>'
        f'{amount}<ul class="{list_cls}">{items}</ul></section>'
    )


def trail(decision):
    if not decision.routing:
        return ""
    rows = []
    for n, step in enumerate(agent_steps(decision), 1):
        result = f'<span class="hl-step__result">{escape(step["result"])}</span>' if step["result"] else "<span></span>"
        rows.append(
            f'<li class="hl-step hl-step--{step["state"]}">'
            f'<span class="hl-step__n" aria-hidden="true">{n}</span>'
            f'<div><p class="hl-step__name">{step["name"]} <span class="hl-step__job">{step["job"]}</span></p>'
            + (f'<p class="hl-step__state">{escape(step["note"])}</p>' if step["note"] else "")
            + f'</div>{result}</li>'
        )
    return ('<section class="hl-steps"><h3 class="hl-trail-title">How it was decided</h3>'
            f'<ol class="hl-trail">{"".join(rows)}</ol></section>')


def empty(title, body):
    return f'<div class="hl-empty" role="status"><strong>{escape(title)}</strong><br>{escape(body)}</div>'


def tally(decisions):
    counts = {s: sum(d.status == s for d in decisions) for s in STATUS}
    present = [(s, n) for s, n in counts.items() if n]
    summary = ", ".join(f"{n} {STATUS[s][0].lower()}" for s, n in present)
    segs = "".join(f'<span class="hl-tally__seg hl-s-{STATUS[s][2]}" style="flex-grow:{n}"></span>' for s, n in present)
    legend = "".join(
        f'<li class="hl-legend__item hl-s-{STATUS[s][2]}"><span class="hl-legend__swatch" aria-hidden="true"></span>'
        f'<span class="hl-legend__count">{n}</span>{STATUS[s][0].lower()}</li>'
        for s, n in present
    )
    return (f'<div class="hl-tally-wrap"><div class="hl-tally" role="img" aria-label="{escape(summary)}">{segs}</div>'
            f'<ul class="hl-legend">{legend}</ul></div>')


def _clip(text, limit=64):
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"


def ledger(records, decisions):
    """Batch results as a ruled ledger with double-underlined totals."""
    by_id = {r["claim_id"]: r for r in records}
    rows = []
    for d in decisions:
        label, glyph, mod = STATUS.get(d.status, (d.status, "", "error"))
        note = _clip(by_id.get(d.claim_id, {}).get("submitted_text", ""))
        why = ", ".join(SHORT_REASONS.get(r, r) for r in d.reasons) or "–"
        risk = f"{d.risk_score:.2f}" if d.risk_score is not None else "–"
        rows.append(
            f'<tr><th scope="row" class="hl-ledger__id">{escape(d.claim_id)}</th>'
            f'<td class="hl-ledger__note">{escape(note)}</td>'
            f'<td class="hl-num">{money(d.amount)}</td><td class="hl-num">{risk}</td>'
            f'<td class="hl-ledger__verdict hl-s-{mod}"><span aria-hidden="true">{glyph}</span> {label}</td>'
            f"<td>{escape(why)}</td></tr>"
        )
    claimed = sum(d.amount or 0 for d in decisions)
    approved = sum(d.amount or 0 for d in decisions if d.status == "auto_approved")
    return (
        '<div class="hl-ledger-scroll" tabindex="0" role="region" aria-label="Batch results">'
        '<table class="hl-ledger"><caption class="hl-sr-only">Decision for each claim in the batch</caption>'
        '<thead><tr><th scope="col">Claim</th><th scope="col">Employee note</th>'
        '<th scope="col" class="hl-num">Amount</th><th scope="col" class="hl-num">Risk</th>'
        '<th scope="col">Decision</th><th scope="col">Why</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody>'
        '<tfoot>'
        f'<tr><th scope="row" colspan="2">Total claimed</th><td class="hl-num">{money(claimed)}</td><td colspan="3"></td></tr>'
        f'<tr><th scope="row" colspan="2">Auto-approved</th><td class="hl-num hl-ledger__total">{money(approved)}</td>'
        '<td colspan="3"></td></tr></tfoot></table></div>'
    )
