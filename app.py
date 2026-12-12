"""Streamlit front end for the expense claim approval workflow."""

import json
import os

import pandas as pd
import streamlit as st

from src.factory import build_workflow, load_claims, to_raw_claim
from src.llm import make_llm
from ui import components as ui

st.set_page_config(page_title="Expense claim review", page_icon="🧾", layout="wide")
st.html(f"<style>{ui.CSS}</style>")

records = load_claims()
results = st.session_state.setdefault("results", {})

st.html(ui.header())

with st.sidebar:
    st.subheader("Model")
    has_key = bool(os.environ.get("OPENAI_API_KEY"))
    backend = st.radio(
        "Model",
        ["mock", "openai"],
        format_func={"mock": "Scripted (offline)", "openai": "OpenAI"}.get,
        index=1 if has_key else 0,
        label_visibility="collapsed",
    )
    if backend == "mock":
        st.caption("Replays saved agent answers, so it is free and works offline.")
    elif not has_key:
        st.warning("Set OPENAI_API_KEY before starting the app to use OpenAI.")

    st.subheader("Decision limits")
    config = dict(
        auto_approve_limit=st.number_input(
            "Auto-approve claims up to ($)", min_value=0.0, value=500.0, step=50.0,
            help="Larger claims always go to a person."),
        risk_threshold=st.slider(
            "Send for review at risk score", min_value=0.0, max_value=1.0, value=0.7, step=0.05,
            help="Claims scoring at or above this go to a person."),
        risk_exempt_limit=st.number_input(
            "Skip the risk check for trusted vendors up to ($)", min_value=0.0, value=100.0, step=10.0),
        max_retries=int(st.number_input(
            "Extra tries per agent", min_value=0, max_value=3, value=1,
            help="How many times to ask again after an unusable answer.")),
    )

settings = (backend, tuple(sorted(config.items())))


def run(fn):
    """Build a workflow for the current settings and run fn on it, reporting failures."""
    try:
        with st.spinner("Assessing…"):
            return fn(build_workflow(make_llm(backend), **config))
    except Exception as exc:
        st.error(f"Could not reach the {backend} model: {exc}. "
                 "Check OPENAI_API_KEY, or switch to the scripted model in the sidebar.")
        return None


def technical_details(decision):
    with st.expander("Technical details"):
        st.markdown("**Routing**")
        st.dataframe(pd.DataFrame([{**r, "rule": json.dumps(r["rule"]) if "rule" in r else ""}
                                   for r in decision.routing]), hide_index=True, width="stretch")
        if decision.rejected_responses:
            st.markdown("**Rejected agent answers**")
            st.dataframe(pd.DataFrame([r.__dict__ for r in decision.rejected_responses]),
                         hide_index=True, width="stretch")
        st.markdown("**Execution trace**")
        st.dataframe(pd.DataFrame([t.__dict__ for t in decision.trace]), hide_index=True, width="stretch")


def claim_view(record, decision, prompt):
    left, right = st.columns([5, 7], gap="large")
    with left:
        st.html(ui.claim_slip(record))
    with right:
        if decision is None:
            st.html(ui.empty("Not assessed yet", prompt))
        else:
            st.html(ui.verdict(decision, config))
            st.html(ui.trail(decision))
            technical_details(decision)


if not records:
    st.html(ui.empty("No claims to review", "Add claims to data/claims.jsonl, one JSON object per line."))
    st.stop()

by_id = {r["claim_id"]: r for r in records}
one_tab, batch_tab = st.tabs(["One claim", "Whole batch"])

with one_tab:
    pick, go = st.columns([4, 1], vertical_alignment="bottom")
    claim_id = pick.selectbox("Claim", list(by_id), key="single_claim",
                              format_func=lambda cid: f"{cid}: {ui._clip(by_id[cid]['submitted_text'], 56)}")
    if go.button("Assess claim", type="primary", width="stretch"):
        decision = run(lambda wf: wf.process(to_raw_claim(by_id[claim_id])))
        if decision is not None:
            results[("one", claim_id, settings)] = decision
    st.caption("A single claim has nothing to compare against, so the duplicate check is skipped. "
               "Use Whole batch to catch duplicates.")
    claim_view(by_id[claim_id], results.get(("one", claim_id, settings)),
               "Assess the claim to see the decision and what each agent found.")

with batch_tab:
    intro, go = st.columns([4, 1], vertical_alignment="center")
    intro.write("Claims are assessed in the order they were submitted. "
                "Each one is compared with the claims before it to catch duplicates.")
    if go.button(f"Assess all {len(records)} claims", type="primary", width="stretch"):
        batch = run(lambda wf: wf.process_batch([to_raw_claim(r) for r in records]))
        if batch is not None:
            results[("batch", settings)] = batch
    batch = results.get(("batch", settings))
    if batch is None:
        st.html(ui.empty("No batch results yet",
                         f"Assess all {len(records)} claims to fill in the ledger."))
    else:
        st.html(ui.tally(batch.results))
        st.html(ui.ledger(records, batch.results))
        st.subheader("Look closer at one claim")
        decisions = {d.claim_id: d for d in batch.results}
        chosen = st.selectbox("Claim", list(decisions), key="batch_claim",
                              format_func=lambda cid: f"{cid}: {ui.STATUS[decisions[cid].status][0]}")
        claim_view(by_id.get(chosen, {"claim_id": chosen, "employee_id": "?", "submitted_text": ""}),
                   decisions[chosen], "")
