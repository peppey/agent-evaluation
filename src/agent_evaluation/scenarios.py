"""Versioned scenario manifests and conservative file snapshots."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import stat

MAX_FILES = 128
MAX_BYTES = 2_000_000
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


def checked_id(value, label):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError(f"Invalid {label}")
    return value


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def read_json(path: Path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("Invalid or oversized JSON file")
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode("utf-8")).hexdigest()


def write_new_json(path, value):
    with path.open("x", encoding="utf-8") as file:
        file.write(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n")


def safe_relative(value):
    if not isinstance(value, str) or not value or "\\" in value:
        raise ValueError("Invalid relative file name")
    path = PurePosixPath(value)
    if path.is_absolute() or path.as_posix() != value or any(p in (".", "..") or p.startswith(".") for p in path.parts):
        raise ValueError("Paths must stay within the scenario and cannot be hidden")
    return value


def files(root: Path) -> dict[str, bytes]:
    """Read bounded ordinary files only; scenario/workspace is a plain snapshot, not a Git checkout."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Snapshot must be an ordinary directory")
    result = {}
    total = 0
    visited = 0
    for p in sorted(root.rglob("*")):
        visited += 1
        if visited > MAX_FILES * 4:
            raise ValueError("Snapshot entry limit exceeded")
        if p.is_symlink():
            raise ValueError("Symbolic links are not allowed")
        if p.is_dir():
            continue
        if not stat.S_ISREG(p.stat().st_mode):
            raise ValueError("Only ordinary files are accepted")
        key = safe_relative(p.relative_to(root).as_posix())
        size = p.stat().st_size
        if len(result) >= MAX_FILES or size > MAX_BYTES - total:
            raise ValueError("Snapshot file/size limit exceeded")
        data = p.read_bytes()
        total += len(data)
        if total > MAX_BYTES:
            raise ValueError("Snapshot size limit exceeded")
        result[key] = data
    return result


def file_hashes(snapshot):
    return {path: sha256(data).hexdigest() for path, data in snapshot.items()}


def materialize(root, snapshot):
    root.mkdir(parents=True, exist_ok=False)
    for name, data in snapshot.items():
        target = root / safe_relative(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    version: str
    language: str
    prompt: str
    editable_paths: tuple[str, ...]
    baseline: dict[str, bytes]
    checks: dict[str, bytes]
    fingerprint: str


def load_scenario(root: Path) -> Scenario:
    manifest = read_json(root / "scenario.json")
    required = {"id", "version", "language", "prompt", "editable_paths"}
    if not isinstance(manifest, dict) or set(manifest) != required:
        raise ValueError("Invalid scenario manifest")
    scenario_id = checked_id(manifest["id"], "scenario id")
    version = manifest["version"]
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Scenario version must be x.y.z")
    language = checked_id(manifest["language"], "language")
    prompt = manifest["prompt"]
    if not isinstance(prompt, str) or not 1 <= len(prompt) <= 8000:
        raise ValueError("Invalid prompt")
    raw_paths = manifest["editable_paths"]
    if not isinstance(raw_paths, list) or not raw_paths:
        raise ValueError("Editable paths must be nonempty")
    editable = tuple(safe_relative(path) for path in raw_paths)
    baseline = files(root / "starter")
    checks = files(root / "checks")
    if len(set(editable)) != len(editable) or not set(editable) <= set(baseline) or not checks:
        raise ValueError("Invalid editable paths or missing checks")
    fingerprint = digest({"manifest": manifest, "starter": file_hashes(baseline), "checks": file_hashes(checks)})
    return Scenario(scenario_id, version, language, prompt, editable, baseline, checks, fingerprint)
