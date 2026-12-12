"""Command-line runner: python -m src.cli [--backend mock|openai] [--json] ..."""

import argparse
import json
import sys
from dataclasses import asdict

from src.factory import DATA_DIR, build_workflow, load_claims, to_raw_claim
from src.llm import make_llm


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Run the expense claim approval workflow.")
    parser.add_argument("--claims", default=DATA_DIR / "claims.jsonl", help="JSON Lines file of claims")
    parser.add_argument("--claim-id", help="process only this claim, without batch context")
    parser.add_argument("--backend", choices=["auto", "mock", "openai"], default="auto",
                        help="LLM backend (auto = OpenAI if OPENAI_API_KEY is set, else mock)")
    parser.add_argument("--auto-approve-limit", type=float, default=500.0)
    parser.add_argument("--risk-threshold", type=float, default=0.7)
    parser.add_argument("--risk-exempt-limit", type=float, default=100.0)
    parser.add_argument("--max-retries", type=int, default=1)
    parser.add_argument("--json", action="store_true", help="print full decisions as JSON")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    records = load_claims(args.claims)
    if args.claim_id:
        records = [r for r in records if r["claim_id"] == args.claim_id]
    if not records:
        print("No matching claims found.", file=sys.stderr)
        return 1

    workflow = build_workflow(
        make_llm(args.backend),
        auto_approve_limit=args.auto_approve_limit,
        risk_threshold=args.risk_threshold,
        risk_exempt_limit=args.risk_exempt_limit,
        max_retries=args.max_retries,
    )
    claims = [to_raw_claim(r) for r in records]
    decisions = ([workflow.process(claims[0])] if args.claim_id
                 else workflow.process_batch(claims).results)

    if args.json:
        print(json.dumps([asdict(d) for d in decisions], indent=2))
        return 0

    print(f"{'CLAIM':<9}{'STATUS':<25}{'AMOUNT':>10}  {'POLICY':<10}{'RISK':>5}  REASONS")
    for d in decisions:
        amount = f"{d.amount:,.2f}" if d.amount is not None else "-"
        risk = f"{d.risk_score:.2f}" if d.risk_score is not None else "-"
        print(f"{d.claim_id:<9}{d.status:<25}{amount:>10}  {d.policy_result or '-':<10}{risk:>5}  "
              f"{', '.join(d.reasons) or '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
