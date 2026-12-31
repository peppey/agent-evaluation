"""Local metadata-only recommendations over an extensible offline catalog."""

from pathlib import Path
import os

from .scenarios import read_json

LANGUAGES = {".py": "python", ".js": "javascript", ".ts": "typescript", ".tsx": "typescript",
             ".jsx": "javascript", ".java": "java", ".go": "go", ".rs": "rust",
             ".cpp": "cpp", ".cc": "cpp", ".c": "c", ".cs": "csharp", ".rb": "ruby"}
IGNORED = {"node_modules", ".git", ".venv", "venv", "__pycache__", "build", "dist", "vendor", "target"}
TECHNOLOGIES = {"pyproject.toml": "python-packaging", "package.json": "node",
                "Cargo.toml": "cargo", "go.mod": "go-modules", "pom.xml": "maven",
                "pytest.ini": "pytest", "requirements.txt": "python-packaging"}


def profile(repo: Path):
    if repo.is_symlink() or not repo.is_dir():
        raise ValueError("Select an ordinary local repository directory")
    counts, technologies = {}, set()
    seen = 0
    truncated = False
    for directory, dirs, names in os.walk(repo, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORED
                         and not (Path(directory) / d).is_symlink())
        for name in sorted(names):
            if name.startswith(".") or (Path(directory) / name).is_symlink():
                continue
            seen += 1
            if seen > 20_000:
                truncated = True
                break
            lang = LANGUAGES.get(Path(name).suffix.lower())
            if lang:
                counts[lang] = counts.get(lang, 0) + 1
            if name in TECHNOLOGIES:
                technologies.add(TECHNOLOGIES[name])
        if truncated:
            break
    return {"languages": dict(sorted(counts.items(), key=lambda item: (-item[1], item[0]))),
            "technologies": sorted(technologies), "scan_truncated": truncated}


def recommend(repo: Path, catalog: Path):
    p = profile(repo)
    data = read_json(catalog)
    if not isinstance(data, list):
        raise ValueError("Catalog must be a list of source or scenario entries")
    ranked = []
    for entry in data:
        if (not isinstance(entry, dict)
                or set(entry) != {"id", "kind", "title", "url", "languages", "technologies", "description"}
                or entry["kind"] not in {"source", "scenario"}
                or not isinstance(entry["languages"], list) or not isinstance(entry["technologies"], list)):
            raise ValueError("Invalid catalog entry")
        languages = sorted(set(entry["languages"]) & set(p["languages"]))
        tech = sorted(set(entry["technologies"]) & set(p["technologies"]))
        if languages or tech:
            ranked.append({"entry": entry, "matched_languages": languages,
                           "matched_technologies": tech, "score": len(languages) * 2 + len(tech)})
    return {"profile": p, "recommendations": sorted(ranked, key=lambda x: (-x["score"], x["entry"]["id"]))}
