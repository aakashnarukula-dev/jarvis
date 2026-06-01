#!/usr/bin/env python3
"""Run the tool-use eval against the REAL configured model.

Builds an agent via ``jarvis.app.build_agent`` and runs ``jarvis.eval.run_eval``
against it, printing a per-scenario table and the overall score. Exits non-zero
when the score falls below ``--min-score`` so it can gate a release.

This needs a live model (cloud key or a reachable Ollama) and is NOT run in CI.
"""
from __future__ import annotations

import argparse
import sys


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run the jarvis tool-use eval against the real model.")
    p.add_argument("--min-score", type=float, default=0.5,
                   help="Minimum overall score required to pass (default: 0.5).")
    p.add_argument("--auto", action="store_true",
                   help="Auto-approve ASK-tier actions while running the eval.")
    return p.parse_args(argv)


def _print_report(report: dict) -> None:
    results = report.get("results", [])
    width = max((len(r["expect_tool"]) for r in results), default=12)
    print(f"{'PASS':<5} {'EXPECTED':<{width}}  CALLED")
    print("-" * (7 + width + 8))
    for r in results:
        mark = "ok" if r["ok"] else "FAIL"
        called = ", ".join(c for c in r["called"] if c) or "(none)"
        print(f"{mark:<5} {r['expect_tool']:<{width}}  {called}")
        print(f"      prompt: {r['prompt']}")
    print("-" * (7 + width + 8))
    print(f"score: {report['score']:.2f}  ({report['passed']}/{report['total']} passed)")


def run(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    from jarvis.app import build_agent
    from jarvis.eval import run_eval

    try:
        agent = build_agent(auto_approve=args.auto)
        report = run_eval(agent)
    except Exception as exc:  # noqa: BLE001 - surface any setup/connectivity failure clearly
        print(
            "error: could not run the eval against a live model.\n"
            f"  {type(exc).__name__}: {exc}\n"
            "  Ensure a model is configured (e.g. ANTHROPIC_API_KEY/OPENAI_API_KEY) "
            "or that Ollama is installed and reachable.",
            file=sys.stderr,
        )
        return 1

    _print_report(report)

    if report["score"] < args.min_score:
        print(f"FAILED: score {report['score']:.2f} < min-score {args.min_score:.2f}", file=sys.stderr)
        return 1
    print(f"OK: score {report['score']:.2f} >= min-score {args.min_score:.2f}")
    return 0


def main(argv: list[str] | None = None) -> None:
    sys.exit(run(argv))


if __name__ == "__main__":
    main()
