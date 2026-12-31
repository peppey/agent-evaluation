# Agent Evaluation

A small, provider-independent benchmark harness for comparing one coding agent with a team of agents on matched software engineering tasks.

The goal is to measure **whether additional orchestration improves task success enough to justify its time, cost and human-review overhead**, rather than assuming more agents are better.

## Status (0.1)

This is an experimental foundation, not a benchmark leaderboard. No model or GitHub agent runs are automated yet, and no agent-quality results are claimed.

- Versioned synthetic Python scenarios with a task, starter files, allowed change scope and separate acceptance tests
- Two configurable experimental arms, reproducibly randomized order and fresh plain workspaces per repetition
- Manual agent adapter: use your existing GitHub Copilot setup or another tool; configure the same model where possible
- Independent, explicitly invoked Python unittest evaluator with a preloaded local Docker image; rejects out-of-scope file changes before evaluation
- Immutable per-job JSON results with candidate file hashes, status and optional operator-supplied credit, duration and intervention metadata
- Descriptive paired summaries that explicitly show errors and missing runs
- Local metadata-only recommendation of Python and non-Python benchmark sources from an expandable JSON catalog

## Get started

Python 3.11+; the core has no runtime dependencies. From this checkout:

```bash
PYTHONPATH=src python -m agent_evaluation prepare \
  --scenario scenarios/normalize-name \
  --config configs/example.json --repeat 2 --seed 42 \
  --out runs/normalize-demo
PYTHONPATH=src python -m agent_evaluation summarize --experiment runs/normalize-demo
```

Preparation does not call any agents, run candidate code, start containers, access GitHub or incur model charges. The summary initially reports every job missing; this is expected.

Each job has a fresh `workspace/`, its own `task.md` and an evaluation-only `job.json`. Read the experiment's `plan.json` in order. Change the example model labels to the actual model and roles before a real run. For each job, provide only the task and starter workspace to the selected agent(s). For GitHub Copilot cloud agent, use a separately authorized disposable private repository per run, with just the starter files; copy the resulting edited allowed files back into that run's workspace. **Do not give agents access to this benchmark checkout, the other arms, original future commits, oracle tests or evaluation records.** No helper creates or pushes GitHub repos.

An evaluator operator keeps the scenario checks separately. After inspecting changed files, explicitly run the evaluator inside an isolated disposable environment with an existing trusted local Python Docker image (it will never pull an image):

```bash
PYTHONPATH=src python -m agent_evaluation evaluate \
  --scenario scenarios/normalize-name \
  --job runs/normalize-demo/001-single \
  --image python:3.12-slim --timeout 60 \
  --confirm-isolated-evaluation
PYTHONPATH=src python -m agent_evaluation summarize --experiment runs/normalize-demo
```

Optionally record measured `--agent-seconds`, `--credits` and `--interventions`. Missing values remain missing. Evaluation duration is not agent duration. Credit data is operator-supplied, not authoritative billing. A failed gate returns a nonzero exit code. Results cannot be overwritten by a subsequent evaluation. Start a new experiment to repeat.

The Docker adapter accepts only a local Unix Docker context, uses the observed preloaded image ID, disables network, runs unprivileged with a read-only filesystem, mounts only copied candidate and check snapshots read-only and applies resource/time limits. It is **not a hardened adversarial sandbox**. Untrusted generated code should only be evaluated in a dedicated disposable VM or similarly isolated test environment, without secrets or production access. This adapter does not prove that tests resist deliberate manipulation by candidate code in the same interpreter; stronger judge isolation is future work. Public bundled checks are not a secret holdout. Build new independent private checks for serious evaluation. The tests validate the Docker command contract offline; a real Docker run is still to be verified.

### Local recommendation

```bash
PYTHONPATH=src python -m agent_evaluation recommend \
  --repo /path/to/selected/checkout --catalog configs/catalog.json
```

The recommender counts recognized file extensions and manifest **names**, not code contents. It does not recursively follow symbolic links or examine hidden or common generated directories. It does not send anything to a provider. The initial catalog contains benchmark *sources* (not thousands of imported test cases) and two bundled scenarios. Extend it with source or individual scenario entries in the same JSON schema. The deterministic language/technology overlap score is a simple baseline, not a trained recommender. GitHub-wide repo selection, public task corpus import and additional language evaluators are planned.

## Experimental design

A and B use identical baseline files, task instructions and scope; test data and experiment configuration are hashed. Use the same model, provider environment and permissions where practical. Run multiple independent repetitions; record model/runtime/version, roles, time and budget. The configuration is descriptive: the manual adapter does not enforce provider identity, resource budgets or run independence. Keep model credit budgets and approvals outside the harness. Compare both equal-budget and natural-cost workflows in separate experiments. A GitHub Copilot single/team comparison is only valid if the actual agent configurations are documented and kept unchanged throughout.

Task success requires all mandatory independent checks and no scope violation. Include incomplete results and errors; distinguish evaluation errors from failed tests. For later statistical analysis aggregate at the task level, not treating repeated runs of one task as independent tasks. A paired benchmark provides a controlled comparison, not a universal conclusion. Public tasks may be known from model training; use new independent scenarios alongside SWE-bench for stronger evidence.

## Extending the project

```text
src/agent_evaluation/
  scenarios.py    # versioned manifests and bounded snapshots
  planning.py     # matched randomized jobs and manual workspaces
  evaluation.py   # evaluator protocol, scope gate, Docker Python adapter
  reporting.py    # explicit matched summaries
  recommend.py    # metadata-only local catalog matcher
  cli.py
scenarios/        # starter and independent checks (never export checks to agents)
configs/          # example arms and public catalog metadata
tests/            # harness tests and fixture acceptance verification
```

Add new scenario folders using the bundled manifest schema. Any change to manifest, starter or checks changes the fingerprint; increment version when editing a scenario. The evaluator supports modifications to declared existing files in v0.1. New-file and deletion tasks, real provider adapters, robust event tracing, SWE-bench Lite/Live imports, cross-language test execution and statistical reports are future work.

Run tests without credentials or network access:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

The test suite includes known starter/fixed synthetic fixture tests, proposal scoping, isolation of workspaces, result handling, catalog matching and mocked evaluator contracts. It does not run Copilot or Docker.

## Public benchmarks

- [SWE-bench Lite](https://www.swebench.com/lite): real Python repository issues
- [SWE-bench-Live](https://github.com/microsoft/SWE-bench-Live): newer and broader issues and curation tools
- [Aider Polyglot](https://github.com/Aider-AI/polyglot-benchmark): multilingual coding exercises

These are references, not vendored data. Follow upstream licenses and protocols before importing any tasks.
