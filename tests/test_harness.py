import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from agent_evaluation.evaluation import DockerPythonEvaluator, Outcome, evaluate_job
from agent_evaluation.planning import load_arms, prepare
from agent_evaluation.recommend import recommend
from agent_evaluation.reporting import summarize
from agent_evaluation.scenarios import load_scenario, materialize, read_json

ROOT = Path(__file__).resolve().parents[1]
SCENARIO = ROOT / "scenarios" / "normalize-name"


class FixtureEvaluator:
    """Only for testing harness behavior, not a real agent or external evaluator."""
    calls = 0

    def evaluate(self, candidate, checks):
        self.calls += 1
        assert "test_names.py" in checks
        return Outcome("pass", "synthetic test double", "fixture", 0.1)


class HarnessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.scenario = load_scenario(SCENARIO)
        self.arms = load_arms(ROOT / "configs" / "example.json")

    def plan(self, repeat=2):
        return prepare(self.scenario, self.arms, repeat, 42, self.root / "experiment")

    def test_prepare_is_reproducible_matched_and_keeps_checks_out(self):
        plan = self.plan()
        again = prepare(self.scenario, self.arms, 2, 42, self.root / "second")
        self.assertEqual(plan, again)
        self.assertEqual(4, len(plan["jobs"]))
        for r in range(1, 3):
            self.assertEqual({"single", "team"}, {j["arm"] for j in plan["jobs"] if j["repetition"] == r})
        for job in plan["jobs"]:
            d = self.root / "experiment" / job["job_id"]
            self.assertEqual(["names.py"], [p.name for p in (d / "workspace").iterdir()])
            self.assertFalse((d / "checks").exists())
            self.assertEqual(job, read_json(d / "job.json"))
        first, second = [self.root / "experiment" / j["job_id"] / "workspace" / "names.py"
                         for j in plan["jobs"][:2]]
        first.write_text("changed")
        self.assertNotEqual(first.read_text(), second.read_text())
        with self.assertRaises(FileExistsError):
            self.plan()

    def test_scope_and_recording(self):
        plan = self.plan(1)
        evaluator = FixtureEvaluator()
        job = self.root / "experiment" / plan["jobs"][0]["job_id"]
        (job / "workspace" / "new.py").write_text("outside scope")
        r = evaluate_job(self.scenario, job, evaluator)
        self.assertEqual("scope_violation", r["status"])
        self.assertEqual(["new.py"], r["forbidden"])
        self.assertEqual(0, evaluator.calls)
        with self.assertRaises(ValueError):
            evaluate_job(self.scenario, job, evaluator)

    def test_allowed_change_and_missing_pair_report(self):
        plan = self.plan(1)
        job = self.root / "experiment" / plan["jobs"][0]["job_id"]
        (job / "workspace" / "names.py").write_text("def normalize_name(name): return ' '.join(name.split())\n")
        result = evaluate_job(self.scenario, job, FixtureEvaluator(), credits=1.5)
        self.assertEqual("pass", result["status"])
        self.assertEqual(["names.py"], result["changed"])
        summary = summarize(job.parent)
        self.assertEqual(0, summary["comparable_pairs"])
        self.assertIsNone(summary["mean_pass_difference_b_minus_a"])
        self.assertEqual(1, sum(arm["missing"] for arm in summary["arms"].values()))

    def test_complete_comparison(self):
        plan = self.plan(1)
        for job in plan["jobs"]:
            path = self.root / "experiment" / job["job_id"]
            if job["arm"] == "single":
                (path / "workspace" / "new.py").write_text("not allowed")
            evaluate_job(self.scenario, path, FixtureEvaluator())
        report = summarize(self.root / "experiment")
        self.assertEqual(1, report["mean_pass_difference_b_minus_a"])
        self.assertEqual(1, report["comparable_pairs"])

    def test_identity_change_blocks(self):
        plan = self.plan(1)
        job = self.root / "experiment" / plan["jobs"][0]["job_id"]
        data = read_json(job / "job.json")
        data["fingerprint"] = "wrong"
        (job / "job.json").write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            evaluate_job(self.scenario, job, FixtureEvaluator())

    def test_plan_rejects_duplicate_or_changed_job(self):
        plan = self.plan(1)
        plan["jobs"][1]["job_id"] = plan["jobs"][0]["job_id"]
        root = self.root / "experiment"
        (root / "plan.json").write_text(json.dumps(plan))
        with self.assertRaises(ValueError):
            summarize(root)

    def test_symlink_rejected(self):
        plan = self.plan(1)
        job = self.root / "experiment" / plan["jobs"][0]["job_id"]
        (job / "workspace" / "escape").symlink_to(self.root)
        with self.assertRaises(ValueError):
            evaluate_job(self.scenario, job, FixtureEvaluator())


class RecommendationTests(unittest.TestCase):
    def test_non_python_and_no_file_content_read(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "main.rs").write_text("not parsed")
            (root / "Cargo.toml").write_text("not parsed")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "ignored.py").write_text("ignored")
            result = recommend(root, ROOT / "configs" / "catalog.json")
            self.assertEqual({"rust": 1}, result["profile"]["languages"])
            ids = {x["entry"]["id"] for x in result["recommendations"]}
            self.assertIn("aider-polyglot", ids)
            self.assertNotIn("swe-bench-lite", ids)


class EvaluatorContractTests(unittest.TestCase):
    def test_docker_missing_is_error_not_pass(self):
        with patch("agent_evaluation.evaluation.subprocess.run", side_effect=FileNotFoundError):
            result = DockerPythonEvaluator("python:3.12").evaluate({}, {})
        self.assertEqual("error", result.status)

    def test_docker_cli_is_constrained_without_running_docker(self):
        identity = "sha256:" + "a" * 64
        responses = [
            subprocess.CompletedProcess([], 0, stdout="unix:///tmp/docker.sock\n"),
            subprocess.CompletedProcess([], 0, stdout=identity + "\n"),
            subprocess.CompletedProcess([], 1),
        ]
        with patch("agent_evaluation.evaluation.subprocess.run", side_effect=responses) as run:
            result = DockerPythonEvaluator("python:3.12").evaluate({"code.py": b"pass"}, {"test_x.py": b"pass"})
        self.assertEqual("fail", result.status)
        command = run.call_args.args[0]
        self.assertIn("--network=none", command)
        self.assertIn("--pull=never", command)
        self.assertIn("--read-only", command)
        self.assertIn(identity, command)
        self.assertEqual(2, sum("readonly" in x for x in command))

    def test_bundled_oracles_reject_starter_and_accept_known_fix(self):
        fixes = {
            "normalize-name": ("names.py", b"def normalize_name(name): return ' '.join(name.split())\n"),
            "mean": ("stats.py", b"def mean_value(values):\n    if not values: raise ValueError('empty')\n    return sum(values) / len(values)\n"),
        }
        # Execute only known checked-in synthetic starter files and the fixed strings above.
        for scenario_name, (name, fixed) in fixes.items():
            scenario = load_scenario(ROOT / "scenarios" / scenario_name)
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                checks = root / "checks"
                materialize(checks, scenario.checks)
                for label, src, expected in (("bad", scenario.baseline, 1),
                                             ("fixed", {**scenario.baseline, name: fixed}, 0)):
                    directory = root / label
                    materialize(directory, src)
                    # -I drops inherited environment; import explicitly from known fixture.
                    cmd = [sys.executable, "-I", "-B", "-c",
                           "import sys,unittest; sys.path.insert(0,sys.argv[1]); "
                           "s=unittest.defaultTestLoader.discover(sys.argv[2]); "
                           "sys.exit(0 if s.countTestCases() and unittest.TextTestRunner().run(s).wasSuccessful() else 1)",
                           str(directory), str(checks)]
                    result = subprocess.run(cmd, capture_output=True, timeout=10)
                    self.assertEqual(expected, result.returncode, result.stderr.decode())


if __name__ == "__main__":
    unittest.main()
