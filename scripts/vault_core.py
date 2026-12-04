"""Find installable items in the vault and install them as symlinks.

Used by vault-ui.py. Three kinds of install, all symlinks into the vault:

  skill, agent, command   linked into <target>/{skills,agents,commands}
  plugin                  an upstream plugin root linked into <target>/skills,
                          which Claude Code loads as <name>@skills-dir
  bundle                  a plugin assembled from vault items, kept in bundles/
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inventory  # noqa: E402
ROOT = inventory.ROOT
BUNDLES = ROOT / "bundles"
# Claude Code follows a symlinked skill directory in a plugin but not a
# symlinked agent or command file, so a bundle copies those and records here
# where each copy came from.
COPIES = ".vault-copies.json"
KIND_DIRS = {"skill": "skills", "agent": "agents", "command": "commands"}
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def uses_plugin_root(skill_dir: Path) -> bool:
    """True if any file in the skill expects to run inside its plugin."""
    for f in skill_dir.rglob("*"):
        if f.is_file() and f.stat().st_size < 1_000_000:
            try:
                if b"CLAUDE_PLUGIN_ROOT" in f.read_bytes():
                    return True
            except OSError:
                pass
    return False


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def scan_components() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for repo in inventory.submodules():
        source = str(repo.relative_to(ROOT))
        items = [inventory.describe(source, k, p, repo) for k, p in inventory.find_components(repo)]
        for c in inventory.dedupe(items):
            md = repo / c.path
            src = md.parent if c.kind == "skill" else md
            text = md.read_text(encoding="utf-8", errors="replace")
            # Skills link by directory using their frontmatter name; agents and
            # commands link by file, where the file stem sets the command name.
            link_name = c.name if c.kind == "skill" else md.name
            cid = f"{source}:{c.path}"
            out[cid] = {
                "id": cid,
                "source": source,
                "group": c.group,
                "kind": c.kind,
                "name": c.name if c.kind == "skill" else md.stem,
                "description": c.description,
                "internal": c.internal,
                "invocation": c.invocation,
                "plugin_root": uses_plugin_root(src) if c.kind == "skill" else "CLAUDE_PLUGIN_ROOT" in text,
                "src": src.resolve(),
                "link": (KIND_DIRS[c.kind], link_name),
                "containers": [],
            }
    return out


def scan_plugins(components: dict[str, dict]) -> dict[str, dict]:
    """Upstream plugins: directories in the submodules with a plugin.json."""
    by_src = {c["src"]: c["id"] for c in components.values()}
    out: dict[str, dict] = {}
    for repo in inventory.submodules():
        source = str(repo.relative_to(ROOT))
        for manifest in sorted(repo.rglob(".claude-plugin/plugin.json")):
            root = manifest.parent.parent
            if inventory.excluded(root.relative_to(repo)):
                continue
            meta = read_json(manifest)
            name = str(meta.get("name") or root.name)
            pid = f"plugin:{root.relative_to(ROOT)}"
            rroot = root.resolve()
            members = [c["id"] for c in components.values()
                       if c["source"] == source and c["src"].is_relative_to(rroot) and not c["internal"]]
            # Some plugins link their parts from elsewhere in the repo.
            for sub in KIND_DIRS.values():
                for link in (root / sub).glob("*") if (root / sub).is_dir() else []:
                    cid = by_src.get(link.resolve())
                    if link.is_symlink() and cid and cid not in members:
                        members.append(cid)
            out[pid] = {
                "id": pid, "source": source, "group": str(root.relative_to(repo)), "kind": "plugin",
                "name": name, "description": inventory.one_line(meta.get("description")),
                "src": rroot, "link": ("skills", name), "members": members,
            }
    return out


def scan_bundles(components: dict[str, dict]) -> dict[str, dict]:
    """Bundles: plugins assembled from vault components, kept in bundles/."""
    by_src = {c["src"]: c["id"] for c in components.values()}
    out: dict[str, dict] = {}
    if not BUNDLES.is_dir():
        return out
    for d in sorted(p for p in BUNDLES.iterdir() if (p / ".claude-plugin/plugin.json").is_file()):
        meta = read_json(d / ".claude-plugin/plugin.json")
        copies = read_json(d / COPIES)
        members, missing, stale = [], [], []
        for sub in KIND_DIRS.values():
            for f in sorted((d / sub).glob("*")) if (d / sub).is_dir() else []:
                rel = f"{sub}/{f.name}"
                cid = copies.get(rel) if rel in copies else by_src.get(f.resolve())
                if cid not in components:
                    missing.append(rel)
                    continue
                members.append(cid)
                if rel in copies and f.read_bytes() != components[cid]["src"].read_bytes():
                    stale.append(rel)
        out[f"bundle:{d.name}"] = {
            "id": f"bundle:{d.name}", "source": "bundles", "group": "", "kind": "bundle",
            "name": d.name, "description": inventory.one_line(meta.get("description")),
            "src": d.resolve(), "link": ("skills", d.name), "members": members, "missing": missing, "stale": stale,
        }
    return out


def scan() -> dict[str, dict]:
    """Every installable item keyed by id."""
    components = scan_components()
    containers = {**scan_plugins(components), **scan_bundles(components)}
    for k in containers.values():
        for cid in k["members"]:
            components[cid]["containers"].append(k["id"])
    names: dict[tuple, int] = {}
    for c in components.values():
        names[c["link"]] = names.get(c["link"], 0) + 1
    for c in components.values():
        c["duplicate"] = names[c["link"]] > 1
    return {**components, **containers}


def link_path(target: Path, c: dict) -> Path:
    sub, name = c["link"]
    return target / sub / name


def status(target: Path, c: dict) -> tuple[str, str]:
    """installed | available | taken (by another vault item) | occupied."""
    p = link_path(target, c)
    if not p.exists() and not p.is_symlink():
        return "available", ""
    if p.is_symlink():
        dest = Path(os.path.realpath(p))
        if dest == c["src"]:
            return "installed", ""
        if dest.is_relative_to(ROOT):
            return "taken", str(dest.relative_to(ROOT))
        return "occupied", f"symlink to {os.readlink(p)}"
    return "occupied", "not managed by the vault"


def install(target: Path, c: dict) -> str:
    st, why = status(target, c)
    if st == "installed":
        return "already installed"
    if st != "available":
        raise ValueError(f"{c['link'][1]}: {st} ({why})")
    p = link_path(target, c)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.symlink_to(c["src"], target_is_directory=c["kind"] != "agent" and c["kind"] != "command")
    return "installed"


def remove(target: Path, c: dict) -> str:
    st, _ = status(target, c)
    if st != "installed":
        return "not installed"
    link_path(target, c).unlink()
    return "removed"


def save_bundle(items: dict[str, dict], name: str, description: str, member_ids: list[str]) -> None:
    """Write bundles/<name>/ as a plugin whose parts link to vault components."""
    if not NAME_RE.match(name):
        raise ValueError("name must be lowercase letters, digits, and hyphens")
    members = []
    for cid in member_ids:
        c = items.get(cid)
        if not c or c["kind"] not in KIND_DIRS:
            raise ValueError(f"not a skill, agent, or command: {cid}")
        members.append(c)
    seen: dict[tuple, str] = {}
    for c in members:
        if c["link"] in seen:
            raise ValueError(f"two members are both named {c['link'][1]}: {seen[c['link']]} and {c['id']}")
        seen[c["link"]] = c["id"]

    d = BUNDLES / name
    (d / ".claude-plugin").mkdir(parents=True, exist_ok=True)
    manifest = {**read_json(d / ".claude-plugin/plugin.json"), "name": name, "description": description}
    manifest.setdefault("version", "0.1.0")
    (d / ".claude-plugin/plugin.json").write_text(json.dumps(manifest, indent=2) + "\n")
    # Rebuild the member links in place, so an installed bundle stays linked.
    for sub in KIND_DIRS.values():
        if (d / sub).is_dir():
            shutil.rmtree(d / sub)
    copies = {}
    for c in members:
        sub, link_name = c["link"]
        (d / sub).mkdir(exist_ok=True)
        if c["kind"] == "skill":
            # Relative links keep the vault movable.
            (d / sub / link_name).symlink_to(os.path.relpath(c["src"], d / sub))
        else:
            shutil.copyfile(c["src"], d / sub / link_name)
            copies[f"{sub}/{link_name}"] = c["id"]
    (d / COPIES).unlink(missing_ok=True)
    if copies:
        (d / COPIES).write_text(json.dumps(copies, indent=2, sort_keys=True) + "\n")


def delete_bundle(target: Path, items: dict[str, dict], name: str) -> None:
    b = items.get(f"bundle:{name}")
    if not b:
        raise ValueError(f"no bundle named {name}")
    remove(target, b)
    shutil.rmtree(BUNDLES / name)


