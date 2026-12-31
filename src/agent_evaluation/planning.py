"""Matched jobs with reproducible randomized order and fresh workspaces."""

from dataclasses import dataclass
from pathlib import Path
import random

from .scenarios import checked_id, digest, materialize, read_json, write_new_json


@dataclass(frozen=True)
class Arm:
    name: str
    adapter: str
    model: str
    roles: tuple[str, ...]


def load_arms(path):
    data = read_json(path)
    if not isinstance(data, dict) or set(data) != {"arms"} or not isinstance(data["arms"], list) or len(data["arms"]) != 2:
        raise ValueError("Configure exactly two arms")
    arms = []
    for value in data["arms"]:
        if not isinstance(value, dict) or set(value) != {"name", "adapter", "model", "roles"}:
            raise ValueError("Invalid arm")
        name = checked_id(value["name"], "arm name")
        adapter = checked_id(value["adapter"], "adapter name")
        model = value["model"]
        roles = value["roles"]
        if not isinstance(model, str) or not model.strip() or len(model) > 160:
            raise ValueError("Provide a model label (not a credential)")
        if not isinstance(roles, list) or not roles or len(roles) > 20:
            raise ValueError("Define the team's roles")
        arms.append(Arm(name, adapter, model, tuple(checked_id(role, "role") for role in roles)))
    if arms[0].name == arms[1].name:
        raise ValueError("Arm names must differ")
    return arms


def arm_dict(arm):
    return {"name": arm.name, "adapter": arm.adapter, "model": arm.model, "roles": list(arm.roles)}


def prepare(scenario, arms, repeat, seed, out: Path):
    if type(repeat) is not int or not 1 <= repeat <= 50 or type(seed) is not int:
        raise ValueError("Invalid repetition or seed")
    if len(arms) != 2 or arms[0].name == arms[1].name:
        raise ValueError("Two distinct arms are required")
    if any(arm.adapter != "manual" for arm in arms):
        raise ValueError("This version supports the manual workspace adapter only")
    plan = {"scenario": scenario.scenario_id, "version": scenario.version,
            "fingerprint": scenario.fingerprint, "seed": seed, "repeat": repeat,
            "arms": [arm_dict(arm) for arm in arms]}
    plan["experiment_id"] = digest(plan)
    rng = random.Random(seed)
    jobs = []
    out.mkdir(parents=True, exist_ok=False)
    for repetition in range(1, repeat + 1):
        ordered = list(arms)
        rng.shuffle(ordered)
        for arm in ordered:
            job_id = f"{repetition:03d}-{arm.name}"
            job = {"job_id": job_id, "arm": arm.name, "repetition": repetition,
                   "scenario": scenario.scenario_id, "version": scenario.version,
                   "fingerprint": scenario.fingerprint, "experiment_id": plan["experiment_id"]}
            folder = out / job_id
            folder.mkdir()
            materialize(folder / "workspace", scenario.baseline)
            write_new_json(folder / "job.json", job)
            # Intentionally do not copy the evaluator, Gold results, or the other arm.
            (folder / "task.md").write_text(
                scenario.prompt + "\n\nAllowed changed files:\n" +
                "\n".join(f"- {name}" for name in scenario.editable_paths) + "\n",
                encoding="utf-8",
            )
            jobs.append(job)
    plan["jobs"] = jobs
    write_new_json(out / "plan.json", plan)
    return plan


def load_plan(root: Path):
    plan = read_json(root / "plan.json")
    required = {"scenario", "version", "fingerprint", "seed", "repeat", "arms", "experiment_id", "jobs"}
    if not isinstance(plan, dict) or set(plan) != required:
        raise ValueError("Invalid experiment plan")
    names = [checked_id(arm["name"], "arm") for arm in plan["arms"]]
    if len(names) != 2 or len(set(names)) != 2 or type(plan["repeat"]) is not int or not 1 <= plan["repeat"] <= 50:
        raise ValueError("Invalid experiment arms or repetitions")
    identity = digest({k: v for k, v in plan.items() if k not in {"experiment_id", "jobs"}})
    if plan["experiment_id"] != identity:
        raise ValueError("Experiment identity mismatch")
    expected = {}
    for repetition in range(1, plan["repeat"] + 1):
        for name in names:
            job_id = f"{repetition:03d}-{name}"
            expected[job_id] = {"job_id": job_id, "arm": name, "repetition": repetition,
                                "scenario": plan["scenario"], "version": plan["version"],
                                "fingerprint": plan["fingerprint"], "experiment_id": identity}
    if not isinstance(plan["jobs"], list) or len(plan["jobs"]) != len(expected):
        raise ValueError("Invalid job inventory")
    for job in plan["jobs"]:
        if not isinstance(job, dict) or expected.pop(job.get("job_id"), None) != job:
            raise ValueError("Unexpected or duplicate job")
    return plan
