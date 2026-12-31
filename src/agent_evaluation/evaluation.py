"""Independent, explicit Docker evaluation; no provider calls or network pulls."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
import re
import subprocess
import tempfile
import time
import uuid

from .planning import load_plan
from .scenarios import files, file_hashes, materialize, read_json, write_new_json


@dataclass(frozen=True)
class Outcome:
    status: str
    detail: str
    evaluator: str
    seconds: float


class Evaluator(Protocol):
    def evaluate(self, candidate: dict[str, bytes], checks: dict[str, bytes]) -> Outcome: ...


def scope_changes(scenario, candidate):
    old, new = file_hashes(scenario.baseline), file_hashes(candidate)
    changed = sorted(name for name in old.keys() | new.keys() if old.get(name) != new.get(name))
    forbidden = sorted(name for name in changed
                       if name not in scenario.editable_paths or name not in old or name not in new)
    return changed, forbidden


class DockerPythonEvaluator:
    """Requires an existing local Docker context and image; never pulls or builds."""

    def __init__(self, image: str, timeout: int = 60):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,200}", image) or not 1 <= timeout <= 600:
            raise ValueError("Invalid image or timeout")
        self.image = image
        self.timeout = timeout

    def evaluate(self, candidate, checks):
        started = time.monotonic()
        evaluator = "docker-python-unittest"
        name = "agent-eval-" + uuid.uuid4().hex
        # A local Unix socket only; no remote Docker host or automatic credential sharing.
        try:
            host = subprocess.run(
                ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
                check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=10,
            ).stdout.strip()
            if not host.startswith("unix:///") or "\n" in host:
                raise ValueError("Only a local Unix Docker context is supported")
            docker = ["docker", "--host", host]
            image_id = subprocess.run(
                docker + ["image", "inspect", "--format", "{{.Id}}", self.image],
                check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=10,
            ).stdout.strip()
            if not re.fullmatch(r"sha256:[a-f0-9]{64}", image_id):
                raise ValueError("Image identity unavailable")
        except (OSError, ValueError, subprocess.SubprocessError):
            return Outcome("error", "local Docker or preloaded image unavailable", evaluator, time.monotonic() - started)
        evaluator += ":" + image_id
        with tempfile.TemporaryDirectory(prefix="agent-eval-") as temp:
            root = Path(temp)
            source, oracle = root / "submission", root / "checks"
            materialize(source, candidate)
            materialize(oracle, checks)
            for path in root.rglob("*"):
                path.chmod(0o755 if path.is_dir() else 0o644)
            root.chmod(0o755)
            if "," in str(root):
                return Outcome("error", "unsupported temporary path", evaluator, time.monotonic() - started)
            cmd = docker + [
                "run", "--rm", "--name", name, "--pull=never", "--network=none",
                "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                "--user=65534:65534", "--pids-limit=64", "--memory=256m", "--cpus=1",
                "--tmpfs=/tmp:rw,noexec,nosuid,size=32m", "--log-driver=none",
                "--mount", f"type=bind,src={source},dst=/submission,readonly",
                "--mount", f"type=bind,src={oracle},dst=/checks,readonly",
                "--workdir=/submission", "--env=PYTHONPATH=/submission",
                "--entrypoint=python", image_id, "-B", "-c",
                "import unittest, sys; suite = unittest.defaultTestLoader.discover('/checks', pattern='test_*.py'); "
                "sys.exit(2 if suite.countTestCases() == 0 else "
                "(0 if unittest.TextTestRunner().run(suite).wasSuccessful() else 1))",
            ]
            try:
                result = subprocess.run(cmd, timeout=self.timeout, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.TimeoutExpired):
                # Stop only the uniquely named container created for this evaluation.
                try:
                    subprocess.run(docker + ["rm", "-f", name], timeout=10,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
                    detail = "timeout or execution error; cleanup confirmed"
                except (OSError, subprocess.SubprocessError):
                    detail = "timeout or execution error; container cleanup unconfirmed"
                return Outcome("error", detail, evaluator, time.monotonic() - started)
        status = "pass" if result.returncode == 0 else "fail" if result.returncode == 1 else "error"
        return Outcome(status, f"unittest exit {result.returncode}", evaluator, time.monotonic() - started)


def evaluate_job(scenario, job_dir: Path, evaluator: Evaluator, *, credits=None, agent_seconds=None, interventions=None):
    if job_dir.is_symlink() or (job_dir / "result.json").exists():
        raise ValueError("Use a fresh job; completed results are immutable")
    job = read_json(job_dir / "job.json")
    plan = load_plan(job_dir.parent)
    if job not in plan["jobs"]:
        raise ValueError("Job does not belong to experiment plan")
    if (job["fingerprint"] != scenario.fingerprint or job["scenario"] != scenario.scenario_id
            or job["version"] != scenario.version or job_dir.name != job["job_id"]):
        raise ValueError("Scenario or job identity mismatch")
    candidate = files(job_dir / "workspace")
    changed, forbidden = scope_changes(scenario, candidate)
    outcome = (Outcome("scope_violation", "Outside allowed change scope", "scope-check", 0.0)
               if forbidden else evaluator.evaluate(candidate, scenario.checks))
    if outcome.status not in {"pass", "fail", "error", "scope_violation"}:
        raise ValueError("Unknown evaluator status")
    result = {**job, "status": outcome.status, "detail": outcome.detail,
              "evaluator": outcome.evaluator, "evaluation_seconds": outcome.seconds,
              "changed": changed, "forbidden": forbidden,
              "candidate_hashes": file_hashes(candidate),
              "credits": credits, "agent_seconds": agent_seconds, "interventions": interventions,
              "measurement_kind": "operator_supplied_metadata"}
    write_new_json(job_dir / "result.json", result)
    return result
