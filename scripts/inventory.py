#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Build an inventory of every skill, agent, and command in the vault.

Scans each submodule under third-party/ and my-skills/ and writes:

  catalog/inventory.csv  one row per component, for filtering and analysis
  catalog/inventory.md   counts by source, kind, and group

Identical files within one source (for example the same skill packaged for
several hosts) are listed once, with the other locations in `also_at`.
"""

from __future__ import annotations

import csv
import hashlib
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIRS = ["my-skills", "third-party"]
CATALOG = ROOT / "catalog"

# Path segments that mark test data, docs, or files a skill loads on demand
# rather than standalone components.
EXCLUDE_PARTS = {"node_modules", "tests", "test", "fixtures", "docs", "references", ".git"}

KNOWN_KEYS = {"name", "description"}

FIELDS = [
    "source",
    "kind",
    "name",
    "description",
    "group",
    "internal",
    "invocation",
    "path",
    "lines",
    "words",
    "support_files",
    "extra_keys",
    "also_at",
    "sha",
    "parse_error",
]


@dataclass
class Component:
    source: str
    kind: str
    path: Path
    group: str
    internal: bool = False
    invocation: str = ""
    name: str = ""
    description: str = ""
    lines: int = 0
    words: int = 0
    support_files: int = 0
    extra_keys: str = ""
    sha: str = ""
    parse_error: str = ""
    also_at: list[str] = field(default_factory=list)


def submodules() -> list[Path]:
    out = []
    for d in SOURCE_DIRS:
        base = ROOT / d
        if base.is_dir():
            out += sorted(p for p in base.iterdir() if p.is_dir())
    return out


def excluded(rel: Path) -> bool:
    return any(part in EXCLUDE_PARTS for part in rel.parts)


def find_components(repo: Path) -> list[tuple[str, Path]]:
    found = []
    for f in repo.rglob("*.md"):
        rel = f.relative_to(repo)
        if excluded(rel):
            continue
        if f.name == "SKILL.md":
            found.append(("skill", f))
        elif f.parent.name == "agents":
            found.append(("agent", f))
        elif f.parent.name == "commands":
            found.append(("command", f))
    return found


def parse_frontmatter(text: str) -> tuple[dict, str]:
    m = re.match(r"^---\s*\n(.*?)\n---\s*(\n|$)", text, re.S)
    if not m:
        return {}, "no frontmatter"
    raw = m.group(1)
    try:
        data = yaml.safe_load(raw)
        if isinstance(data, dict):
            return data, ""
        return {}, "frontmatter is not a mapping"
    except yaml.YAMLError as e:
        # Fall back to simple `key: value` lines so a stray colon in a
        # description does not drop the component's metadata.
        data = {}
        for line in raw.splitlines():
            km = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
            if km:
                data[km.group(1)] = km.group(2).strip().strip("'\"")
        return data, f"yaml error: {str(e).splitlines()[0]}"


def one_line(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def first_paragraph(text: str, limit: int = 200) -> str:
    """Description fallback for commands, which often have no frontmatter."""
    body = re.sub(r"^---\s*\n.*?\n---\s*\n", "", text, flags=re.S)
    for para in re.split(r"\n\s*\n", body):
        para = one_line(para)
        if para and not para.startswith("#"):
            return para[:limit]
    return ""


def truthy(value) -> bool:
    return str(value).strip().lower() in ("true", "yes", "1")


def invocation(meta: dict) -> str:
    """How a component is triggered: by the model, by the user, or both."""
    if truthy(meta.get("disable-model-invocation")):
        return "user"
    if "user-invocable" in meta and not truthy(meta["user-invocable"]):
        return "model"
    return "both"


def describe(source: str, kind: str, path: Path, repo: Path) -> Component:
    rel = path.relative_to(repo)
    text = path.read_text(encoding="utf-8", errors="replace")
    meta, err = parse_frontmatter(text)
    if kind == "command" and err == "no frontmatter":
        err = ""

    if kind == "skill":
        skill_dir = path.parent
        # A repo that is itself one skill keeps SKILL.md at its root.
        group = "." if skill_dir == repo else str(skill_dir.parent.relative_to(repo))
        default_name = skill_dir.name
        support = sum(1 for p in skill_dir.rglob("*") if p.is_file() and p != path)
    else:
        group = str(path.parent.relative_to(repo))
        default_name = path.stem
        support = 0

    return Component(
        source=source,
        kind=kind,
        path=rel,
        group=group,
        # Dot directories hold a repo's own contributor tooling.
        internal=any(part.startswith(".") for part in rel.parts),
        invocation="agent" if kind == "agent" else invocation(meta),
        name=one_line(meta.get("name")) or default_name,
        description=one_line(meta.get("description")) or first_paragraph(text),
        lines=text.count("\n") + 1,
        words=len(text.split()),
        support_files=support,
        extra_keys=",".join(sorted(k for k in meta if k not in KNOWN_KEYS)),
        sha=hashlib.sha256(text.encode()).hexdigest()[:12],
        parse_error=err,
    )


def dedupe(items: list[Component]) -> list[Component]:
    """Collapse identical files within a source, keeping the shortest path."""
    by_sha: dict[str, list[Component]] = defaultdict(list)
    for c in items:
        by_sha[c.sha].append(c)
    out = []
    for group in by_sha.values():
        group.sort(key=lambda c: (len(c.path.parts), str(c.path)))
        keep = group[0]
        keep.also_at = [str(c.path) for c in group[1:]]
        out.append(keep)
    return out


def commit_of(repo: Path) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), "describe", "--always", "--tags"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except subprocess.CalledProcessError:
        return "unknown"


def write_csv(rows: list[Component]) -> None:
    with open(CATALOG / "inventory.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for c in rows:
            w.writerow({
                **{k: getattr(c, k) for k in FIELDS if k not in ("path", "also_at")},
                "path": str(c.path),
                "also_at": ";".join(c.also_at),
            })


def write_summary(rows: list[Component], commits: dict[str, str]) -> None:
    kinds = ["skill", "agent", "command"]
    by_source = defaultdict(Counter)
    groups = defaultdict(Counter)
    for c in rows:
        by_source[c.source][c.kind] += 1
        groups[c.source][(c.kind, c.group)] += 1

    out = [
        "# Inventory",
        "",
        "Generated by `scripts/inventory.py`. Details are in `inventory.csv`.",
        "",
        "| Source | Version | " + " | ".join(k.capitalize() + "s" for k in kinds) + " |",
        "| --- | --- | " + " | ".join("---:" for _ in kinds) + " |",
    ]
    for src in sorted(commits):
        counts = " | ".join(str(by_source[src][k]) for k in kinds)
        out.append(f"| `{src}` | `{commits[src]}` | {counts} |")
    total = " | ".join(str(sum(by_source[s][k] for s in by_source)) for k in kinds)
    out.append(f"| **Total** | | {total} |")

    out += ["", "## Groups", ""]
    for src in sorted(groups):
        out.append(f"### `{src}`")
        out.append("")
        for (kind, grp), n in sorted(groups[src].items()):
            out.append(f"- {kind}: `{grp}` ({n})")
        out.append("")

    errors = [c for c in rows if c.parse_error]
    if errors:
        out += ["## Frontmatter issues", ""]
        for c in errors:
            out.append(f"- `{c.source}/{c.path}`: {c.parse_error}")
        out.append("")

    (CATALOG / "inventory.md").write_text("\n".join(out))


def main() -> int:
    CATALOG.mkdir(exist_ok=True)
    rows: list[Component] = []
    commits: dict[str, str] = {}
    for repo in submodules():
        source = str(repo.relative_to(ROOT))
        commits[source] = commit_of(repo)
        items = [describe(source, k, p, repo) for k, p in find_components(repo)]
        rows += dedupe(items)

    rows.sort(key=lambda c: (c.source, c.kind, c.group, c.name))
    write_csv(rows)
    write_summary(rows, commits)
    print(f"{len(rows)} components from {len(commits)} sources -> {CATALOG.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
