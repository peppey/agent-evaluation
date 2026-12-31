"""Report matched pairs, never silently drop missing or failed runs."""

from pathlib import Path
from .scenarios import read_json
from .planning import load_plan


def summarize(root: Path):
    plan = load_plan(root)
    names = [arm["name"] for arm in plan["arms"]]
    results = {name: {"pass": 0, "fail": 0, "error": 0, "scope_violation": 0, "missing": 0,
                      "credits_observed": 0, "credits_total": 0.0} for name in names}
    observed = {}
    for job in plan["jobs"]:
        path = root / job["job_id"] / "result.json"
        if not path.exists():
            results[job["arm"]]["missing"] += 1
            continue
        r = read_json(path)
        if any(r.get(key) != value for key, value in job.items()):
            raise ValueError("Result does not belong to planned job")
        status = r["status"]
        if status not in {"pass", "fail", "error", "scope_violation"}:
            raise ValueError("Invalid result status")
        arm = results[job["arm"]]
        arm[status] += 1
        if r.get("credits") is not None:
            arm["credits_observed"] += 1
            arm["credits_total"] += r["credits"]
        observed[(job["repetition"], job["arm"])] = status

    for arm in results.values():
        if arm["credits_observed"] == 0:
            arm["credits_total"] = None
    pairs = []
    for n in range(1, plan["repeat"] + 1):
        a, b = (observed.get((n, name)) for name in names)
        pairs.append({"repetition": n, names[0]: a or "missing", names[1]: b or "missing",
                      "pass_difference_b_minus_a": None if a in (None, "error") or b in (None, "error")
                      else int(b == "pass") - int(a == "pass")})
    differences = [p["pass_difference_b_minus_a"] for p in pairs if p["pass_difference_b_minus_a"] is not None]
    return {"experiment_id": plan["experiment_id"], "scenario": plan["scenario"], "version": plan["version"],
            "arms": results, "pairs": pairs, "comparable_pairs": len(differences),
            "mean_pass_difference_b_minus_a": sum(differences) / len(differences) if differences else None,
            "warning": "Descriptive per-scenario only. Missing/error pairs excluded explicitly; no significance claim."}
