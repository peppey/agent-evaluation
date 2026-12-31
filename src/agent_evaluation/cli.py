"""Command line entry points; no implicit calls to coding agents."""

import argparse
import json
import math
from pathlib import Path

from .evaluation import DockerPythonEvaluator, evaluate_job
from .planning import load_arms, prepare
from .recommend import recommend
from .reporting import summarize
from .scenarios import load_scenario


def nonnegative_number(value):
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("Use a finite nonnegative number")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description="Paired coding-agent evaluation")
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("prepare", help="Create fresh workspaces; no agent execution")
    p.add_argument("--scenario", type=Path, required=True)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--repeat", type=int, default=2)
    p.add_argument("--seed", type=int, default=42)
    e = commands.add_parser("evaluate", help="Explicitly run independent tests in local Docker")
    e.add_argument("--scenario", type=Path, required=True)
    e.add_argument("--job", type=Path, required=True)
    e.add_argument("--image", required=True, help="Preloaded local Python image")
    e.add_argument("--timeout", type=int, default=60)
    e.add_argument("--credits", type=nonnegative_number)
    e.add_argument("--agent-seconds", type=nonnegative_number)
    e.add_argument("--interventions", type=int)
    e.add_argument("--confirm-isolated-evaluation", action="store_true", required=True)
    s = commands.add_parser("summarize", help="Summarize actual and missing matched results")
    s.add_argument("--experiment", type=Path, required=True)
    r = commands.add_parser("recommend", help="Match local repo file extensions to catalog entries")
    r.add_argument("--repo", type=Path, required=True)
    r.add_argument("--catalog", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            result = prepare(load_scenario(args.scenario), load_arms(args.config), args.repeat, args.seed, args.out)
        elif args.command == "evaluate":
            if args.interventions is not None and args.interventions < 0:
                raise ValueError("Interventions cannot be negative")
            scenario = load_scenario(args.scenario)
            if scenario.language != "python":
                raise ValueError("Docker Python evaluator supports Python scenarios only")
            result = evaluate_job(scenario, args.job, DockerPythonEvaluator(args.image, args.timeout),
                                  credits=args.credits, agent_seconds=args.agent_seconds,
                                  interventions=args.interventions)
        elif args.command == "summarize":
            result = summarize(args.experiment)
        else:
            result = recommend(args.repo, args.catalog)
    except (OSError, ValueError, TypeError, KeyError) as err:
        parser.exit(2, f"Evaluation error: {err}\n")
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    return 0 if args.command != "evaluate" or result["status"] == "pass" else 1
