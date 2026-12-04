#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Local web UI to install vault skills, agents, and commands into ~/.claude.

Shows every component as a tree (source -> group -> component) with
checkboxes. Installing a component creates a symlink in the target directory
that points into the vault, so `git submodule update` updates it in place.
Removing deletes only symlinks that point into the vault.

    ./scripts/vault-ui.py                 # serves http://127.0.0.1:8765
    ./scripts/vault-ui.py --target DIR    # install somewhere other than ~/.claude
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inventory  # noqa: E402

ROOT = inventory.ROOT
KIND_DIRS = {"skill": "skills", "agent": "agents", "command": "commands"}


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


def scan() -> dict[str, dict]:
    """Return every component keyed by id, with its source and link paths."""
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
                "src": src,
                "link": (KIND_DIRS[c.kind], link_name),
            }
    names: dict[tuple, int] = {}
    for c in out.values():
        names[c["link"]] = names.get(c["link"], 0) + 1
    for c in out.values():
        c["duplicate"] = names[c["link"]] > 1
    return out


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
        if dest == c["src"].resolve():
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
    p.symlink_to(c["src"].resolve(), target_is_directory=c["kind"] == "skill")
    return "installed"


def remove(target: Path, c: dict) -> str:
    st, _ = status(target, c)
    if st != "installed":
        return "not installed"
    link_path(target, c).unlink()
    return "removed"


class Handler(BaseHTTPRequestHandler):
    target: Path
    components: dict[str, dict]

    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass

    def send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data, code: int = 200) -> None:
        self.send(code, json.dumps(data).encode(), "application/json")

    def items(self) -> list[dict]:
        rows = []
        for c in self.components.values():
            st, why = status(self.target, c)
            row = {k: v for k, v in c.items() if k not in ("src", "link")}
            row.update(status=st, status_detail=why, link="/".join(c["link"]))
            rows.append(row)
        rows.sort(key=lambda r: (r["source"], r["group"], r["kind"], r["name"]))
        return rows

    def do_GET(self):
        if self.path == "/":
            self.send(200, PAGE.encode(), "text/html; charset=utf-8")
        elif self.path == "/api/items":
            self.send_json({"target": str(self.target), "items": self.items()})
        else:
            self.send(404, b"not found", "text/plain")

    def do_POST(self):
        # A custom header forces a CORS preflight, which this server never
        # answers, so other web pages cannot change the install.
        if self.path != "/api/apply" or self.headers.get("X-Vault") != "1":
            return self.send(403, b"forbidden", "text/plain")
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        results = []
        # Removals first, so swapping two items with the same name works in one apply.
        for action, fn in (("remove", remove), ("install", install)):
            for cid in body.get(action, []):
                c = self.components.get(cid)
                if not c:
                    results.append({"id": cid, "ok": False, "msg": "unknown component"})
                    continue
                try:
                    results.append({"id": cid, "ok": True, "msg": fn(self.target, c)})
                except (OSError, ValueError) as e:
                    results.append({"id": cid, "ok": False, "msg": str(e)})
        self.send_json({"results": results, "items": self.items()})


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Skill Vault</title>
<style>
  :root { --fg:#1d1d1f; --muted:#6e6e73; --line:#e5e5ea; --accent:#2f6feb; --bg:#fff; }
  @media (prefers-color-scheme: dark) { :root { --fg:#e8e8ea; --muted:#9a9aa0; --line:#2c2c30; --accent:#6ea0ff; --bg:#161618; } }
  body { font: 14px/1.45 system-ui, sans-serif; color: var(--fg); background: var(--bg); margin: 0; }
  header { position: sticky; top: 0; background: var(--bg); border-bottom: 1px solid var(--line);
           padding: 12px 20px; display: flex; gap: 12px; align-items: center; flex-wrap: wrap; z-index: 1; }
  h1 { font-size: 16px; margin: 0 8px 0 0; }
  input[type=search] { padding: 6px 10px; border: 1px solid var(--line); border-radius: 6px; width: 260px;
                       background: var(--bg); color: var(--fg); }
  button { padding: 6px 14px; border-radius: 6px; border: 1px solid var(--line); background: var(--bg);
           color: var(--fg); cursor: pointer; }
  button.primary { background: var(--accent); border-color: var(--accent); color: #fff; }
  button:disabled { opacity: .45; cursor: default; }
  .muted { color: var(--muted); font-size: 12px; }
  main { padding: 8px 20px 60px; }
  details { margin: 2px 0; } summary { cursor: pointer; padding: 4px 0; }
  details details { margin-left: 22px; }
  .row { display: grid; grid-template-columns: 22px minmax(180px, 260px) 1fr; gap: 6px; padding: 4px 0 4px 44px;
         border-bottom: 1px solid var(--line); align-items: start; }
  .row .name { font-family: ui-monospace, monospace; }
  .desc { color: var(--muted); font-size: 12.5px; }
  .tag { display: inline-block; font-size: 11px; padding: 0 6px; border-radius: 9px; margin-left: 4px;
         border: 1px solid var(--line); color: var(--muted); }
  .tag.inst { border-color: #2da44e; color: #2da44e; }
  .tag.warn { border-color: #bf8700; color: #bf8700; }
  .tag.bad { border-color: #cf222e; color: #cf222e; }
  .row.changed { background: color-mix(in srgb, var(--accent) 10%, transparent); }
  .count { color: var(--muted); font-size: 12px; margin-left: 6px; }
  #log { font-size: 12px; }
</style></head><body>
<header>
  <h1>Skill Vault</h1>
  <input type="search" id="q" placeholder="Filter by name or description">
  <label class="muted"><input type="checkbox" id="showInternal"> internal</label>
  <label class="muted"><input type="checkbox" id="onlyInstalled"> installed only</label>
  <button id="reset">Reset</button>
  <button id="apply" class="primary" disabled>Apply</button>
  <span id="summary" class="muted"></span>
  <span class="muted">target: <code id="target"></code></span>
  <div id="log" style="flex-basis:100%"></div>
</header>
<main id="tree"></main>
<script>
let items = [], want = new Map(), open = new Set();
const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

async function load(data) {
  if (!data) data = await (await fetch('/api/items')).json();
  items = data.items; $('#target').textContent = data.target ?? $('#target').textContent;
  want = new Map(items.map(i => [i.id, i.status === 'installed']));
  render();
}

function visible(i) {
  const q = $('#q').value.toLowerCase();
  if (!$('#showInternal').checked && i.internal) return false;
  if ($('#onlyInstalled').checked && i.status !== 'installed') return false;
  return !q || (i.name + ' ' + i.description + ' ' + i.group).toLowerCase().includes(q);
}
const selectable = i => i.status === 'installed' || i.status === 'available';

function tags(i) {
  let t = `<span class="tag">${i.kind}</span>`;
  if (i.invocation === 'user') t += '<span class="tag">user-only</span>';
  if (i.status === 'installed') t += '<span class="tag inst">installed</span>';
  if (i.status === 'taken') t += `<span class="tag bad" title="${esc(i.status_detail)}">name taken by another vault item</span>`;
  if (i.status === 'occupied') t += `<span class="tag bad" title="${esc(i.status_detail)}">name in use: ${esc(i.status_detail)}</span>`;
  if (i.duplicate) t += '<span class="tag warn" title="Another vault item installs under the same name">duplicate name</span>';
  if (i.plugin_root) t += '<span class="tag warn" title="Uses ${CLAUDE_PLUGIN_ROOT}; may need its whole plugin">plugin-dependent</span>';
  return t;
}

function groupBox(list, key) {
  const sel = list.filter(selectable), on = sel.filter(i => want.get(i.id)).length;
  const dis = sel.length ? '' : 'disabled';
  return `<input type="checkbox" data-group="${esc(key)}" ${on && on === sel.length ? 'checked' : ''}
          ${dis} data-indet="${on > 0 && on < sel.length}" onclick="event.stopPropagation()">`;
}

function render() {
  const vis = items.filter(visible), tree = {};
  for (const i of vis) ((tree[i.source] ??= {})[i.group] ??= []).push(i);
  const forceOpen = $('#q').value !== '';
  let html = '';
  for (const [src, groups] of Object.entries(tree)) {
    const all = Object.values(groups).flat(), n = all.filter(i => i.status === 'installed').length;
    html += `<details data-key="${esc(src)}" ${forceOpen || open.has(src) ? 'open' : ''}><summary>${groupBox(all, src)}
             <b>${esc(src)}</b><span class="count">${all.length} items, ${n} installed</span></summary>`;
    for (const [grp, list] of Object.entries(groups)) {
      const k = src + '|' + grp;
      html += `<details data-key="${esc(k)}" ${forceOpen || open.has(k) ? 'open' : ''}><summary>${groupBox(list, k)}
               ${esc(grp)}<span class="count">${list.length}</span></summary>`;
      for (const i of list) {
        const changed = want.get(i.id) !== (i.status === 'installed');
        html += `<div class="row ${changed ? 'changed' : ''}">
          <input type="checkbox" data-id="${esc(i.id)}" ${want.get(i.id) ? 'checked' : ''} ${selectable(i) ? '' : 'disabled'}>
          <span class="name">${esc(i.name)}</span>
          <span><span class="desc">${esc(i.description)}</span> ${tags(i)}</span></div>`;
      }
      html += '</details>';
    }
    html += '</details>';
  }
  $('#tree').innerHTML = html || '<p class="muted">Nothing matches.</p>';
  document.querySelectorAll('[data-indet=true]').forEach(e => e.indeterminate = true);
  const add = items.filter(i => want.get(i.id) && i.status !== 'installed').length;
  const rm = items.filter(i => !want.get(i.id) && i.status === 'installed').length;
  $('#summary').textContent = add || rm ? `${add} to install, ${rm} to remove` : '';
  $('#apply').disabled = !(add || rm);
}

$('#tree').addEventListener('toggle', e => {
  const k = e.target.dataset.key; if (!k || $('#q').value) return;
  e.target.open ? open.add(k) : open.delete(k);
}, true);

$('#tree').addEventListener('change', e => {
  const el = e.target;
  if (el.dataset.id) want.set(el.dataset.id, el.checked);
  if (el.dataset.group) {
    const [src, grp] = el.dataset.group.split('|');
    for (const i of items.filter(visible))
      if (i.source === src && (grp === undefined || i.group === grp) && selectable(i)) want.set(i.id, el.checked);
  }
  render();
});

['#q', '#showInternal', '#onlyInstalled'].forEach(s => $(s).addEventListener('input', render));
$('#reset').onclick = () => load();

$('#apply').onclick = async () => {
  const install = items.filter(i => want.get(i.id) && i.status !== 'installed').map(i => i.id);
  const remove = items.filter(i => !want.get(i.id) && i.status === 'installed').map(i => i.id);
  $('#apply').disabled = true;
  const res = await fetch('/api/apply', { method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Vault': '1' },
    body: JSON.stringify({ install, remove }) });
  const data = await res.json();
  const bad = data.results.filter(r => !r.ok);
  const ok = data.results.length - bad.length;
  $('#log').innerHTML = `<span class="muted">${ok} change(s) applied.</span>` +
    bad.map(r => `<div class="tag bad">${esc(r.id)}: ${esc(r.msg)}</div>`).join(' ');
  load(data);
};

load();
</script></body></html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", type=Path, default=Path.home() / ".claude", help="default: ~/.claude")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    args = ap.parse_args()

    Handler.target = args.target.expanduser().resolve()
    Handler.components = scan()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"{len(Handler.components)} components; installing into {Handler.target}")
    print(f"Serving {url}  (Ctrl-C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
