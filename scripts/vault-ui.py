#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml", "nicegui>=4.1", "pywebview[qt]", "opentelemetry-api<1.46"]
# ///
"""Desktop app to install vault skills, plugins, and bundles into ~/.claude.

  Plugins & bundles tab   install whole plugins with their prefix
                          (/superpowers:tdd), and build bundles: plugins you
                          assemble from skills of any source (/picks:tdd)
  Skills tab              install single skills, agents, and commands
                          without a prefix (/tdd)

Every install is a symlink into the vault, so `git submodule update` updates
what is installed. See vault_core.py for the details.

    ./scripts/vault-ui.py                 # opens a window, installs into ~/.claude
    ./scripts/vault-ui.py --browser       # use a browser tab instead of a window
    ./scripts/vault-ui.py --target DIR    # install somewhere other than ~/.claude
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from nicegui import ui

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vault_core as core  # noqa: E402

CONTAINERS = ("plugin", "bundle")

# Match a node on its name or description, case ignored.
FILTER_JS = """
window.vaultFilter = (node, filter) => {
  const f = filter.toLowerCase();
  return (node.label + ' ' + (node.desc || '')).toLowerCase().includes(f);
};
"""

HEADER_SLOT = r"""
<div class="row items-center no-wrap full-width q-gutter-x-sm" style="min-width:0">
  <span v-if="props.node.children" class="text-weight-medium">{{ props.node.label }}</span>
  <span v-else class="vault-name">{{ props.node.label }}</span>
  <span v-if="props.node.count" class="text-caption text-grey-6">{{ props.node.count }}</span>
  <span v-if="props.node.desc" class="vault-desc">{{ props.node.desc }}
    <q-tooltip max-width="40em" :delay="600">{{ props.node.desc }}</q-tooltip></span>
  <q-badge v-for="t in props.node.tags" :key="t.text" :color="t.color" outline :label="t.text">
    <q-tooltip v-if="t.tip">{{ t.tip }}</q-tooltip></q-badge>
</div>
"""

CSS = """
.vault-name { font-family: ui-monospace, monospace; min-width: 15em; }
.vault-desc { color: var(--q-grey); font-size: 12.5px; overflow: hidden; text-overflow: ellipsis;
              white-space: nowrap; flex: 1 1 auto; min-width: 0; opacity: .75; }
.q-tree__node-header { padding-top: 1px; padding-bottom: 1px; }
"""


def plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


class App:
    def __init__(self, target: Path):
        self.target = target
        self.items: dict[str, dict] = {}
        self.st: dict[str, tuple[str, str]] = {}
        self.want: set[str] = set()       # installed after Apply, or bundle members while editing
        self.edit: dict | None = None     # {"name", "is_new"} while editing a bundle
        self.leaves: set[str] = set()     # component ids currently in the tree
        self.rescan()

    # ---- state -------------------------------------------------------------

    def rescan(self) -> None:
        self.items = core.scan()
        self.refresh_status()

    def refresh_status(self) -> None:
        self.st = {i: core.status(self.target, c) for i, c in self.items.items()}

    def installed(self, cid: str) -> bool:
        return self.st[cid][0] == "installed"

    def selectable(self, cid: str) -> bool:
        if self.edit:
            return self.items[cid]["kind"] not in CONTAINERS
        return self.st[cid][0] in ("installed", "available")

    def reset_want(self) -> None:
        if self.edit:
            b = self.items.get(f"bundle:{self.edit['name']}")
            self.want = set(b["members"]) if b else set()
        else:
            self.want = {i for i in self.items if self.installed(i)}

    def pending(self) -> tuple[list[str], list[str]]:
        add = [i for i in self.want if not self.installed(i)]
        rm = [i for i in self.items if self.installed(i) and i not in self.want]
        return add, rm

    # ---- layout ------------------------------------------------------------

    def build(self) -> None:
        ui.add_head_html(f"<script>{FILTER_JS}</script><style>{CSS}</style>")
        ui.dark_mode(None)
        with ui.header().classes("items-center gap-3 bg-primary"):
            ui.label("Skill Vault").classes("text-h6")
            self.search = ui.input(placeholder="Filter by name or description", on_change=self.on_search) \
                .props("dense dark standout clearable debounce=200").classes("w-72")
            self.show_internal = ui.switch("internal", on_change=self.render).props("dark dense")
            self.only_installed = ui.switch("installed only", on_change=self.render).props("dark dense")
            ui.space()
            self.summary = ui.label().classes("text-caption")
            ui.button("Reset", on_click=self.on_reset).props("flat color=white")
            self.apply_btn = ui.button("Apply", on_click=self.on_apply).props("color=white text-color=primary")

        with ui.card().classes("w-full q-mt-sm").props("flat bordered") as banner:
            self.banner = banner
            with ui.row().classes("items-center w-full"):
                ui.icon("inventory_2", size="sm").classes("text-primary")
                self.banner_title = ui.label().classes("text-weight-medium")
                self.b_name = ui.input("Bundle name", on_change=self.render_header) \
                    .props("dense outlined").classes("w-48")
                self.b_desc = ui.input("Description").props("dense outlined").classes("flex-grow")
                ui.button("Cancel", on_click=self.stop_edit).props("flat")
                self.save_btn = ui.button("Save bundle", icon="save", on_click=self.on_save)
            ui.label("Check the members in the Skills tab. Plugins cannot be bundle members.") \
                .classes("text-caption text-grey-7")

        with ui.row().classes("w-full items-center"):
            with ui.tabs().classes("text-primary") as tabs:
                self.tab_plugins = ui.tab("Plugins & bundles", icon="extension")
                self.tab_skills = ui.tab("Skills", icon="description")
            self.tabs = tabs
            ui.space()
            ui.label(f"Installing into {self.target}").classes("text-caption text-grey-6")

        with ui.tab_panels(tabs, value=self.tab_plugins).classes("w-full") as panels:
            self.panels = panels
            with ui.tab_panel(self.tab_plugins):
                with ui.row().classes("items-center"):
                    ui.label("Installed with a prefix, such as /superpowers:tdd").classes("text-grey-7")
                    self.new_btn = ui.button("New bundle", icon="add",
                                             on_click=lambda: self.start_edit("", True)).props("outline")
                self.plugin_list = ui.column().classes("w-full gap-0")
            with ui.tab_panel(self.tab_skills):
                self.tree_hint = ui.label().classes("text-grey-7")
                self.tree = ui.tree([], tick_strategy="leaf-filtered", on_tick=self.on_tick,
                                    on_expand=lambda e: None).classes("w-full")
                self.tree.props(":filter-method=window.vaultFilter no-transition")
                self.tree.add_slot("default-header", HEADER_SLOT)

        self.reset_want()
        self.render()

    # ---- rendering ---------------------------------------------------------

    def tags(self, c: dict) -> list[dict]:
        cid, (st, why) = c["id"], self.st[c["id"]]
        t = [{"text": c["kind"], "color": "grey"}]
        if c.get("invocation") == "user":
            t.append({"text": "user-only", "color": "grey", "tip": "Runs only when you invoke it"})
        if not self.edit:
            if st == "installed":
                t.append({"text": "installed", "color": "positive"})
            elif st == "taken":
                t.append({"text": "name taken", "color": "negative", "tip": f"Installed from {why}"})
            elif st == "occupied":
                t.append({"text": "name in use", "color": "negative", "tip": why})
            if self.selectable(cid) and (cid in self.want) != (st == "installed"):
                t.append({"text": "will install" if cid in self.want else "will remove", "color": "primary"})
        for k in (self.items[x] for x in c.get("containers", [])):
            if self.installed(k["id"]):
                twice = self.installed(cid)
                t.append({"text": f"via {k['name']}", "color": "warning" if twice else "positive",
                          "tip": "Also installed on its own, so it appears twice" if twice else ""})
        if c.get("duplicate"):
            t.append({"text": "duplicate name", "color": "warning",
                      "tip": "Another vault item installs under the same name"})
        if c.get("plugin_root"):
            t.append({"text": "plugin-dependent", "color": "warning",
                      "tip": "Uses ${CLAUDE_PLUGIN_ROOT}; install its plugin instead"})
        return t

    def visible(self, c: dict) -> bool:
        if c["kind"] in CONTAINERS:
            return False
        if c["internal"] and not self.show_internal.value:
            return False
        return bool(self.edit or not self.only_installed.value or self.installed(c["id"]))

    def render(self) -> None:
        self.render_plugins()
        self.render_tree()
        self.render_header()

    def render_tree(self) -> None:
        tree: dict[str, dict[str, list[dict]]] = {}
        for c in sorted(self.items.values(), key=lambda c: (c["source"], c["group"], c["kind"], c["name"])):
            if self.visible(c):
                tree.setdefault(c["source"], {}).setdefault(c["group"], []).append(c)
        nodes, self.leaves = [], set()
        word = "in bundle" if self.edit else "checked"
        for src, groups in tree.items():
            children = []
            for grp, comps in groups.items():
                leaves = []
                for c in comps:
                    self.leaves.add(c["id"])
                    leaves.append({"id": c["id"], "label": c["name"], "desc": c["description"],
                                   "tags": self.tags(c), "disabled": not self.selectable(c["id"])})
                n = sum(1 for c in comps if c["id"] in self.want)
                children.append({"id": f"{src}|{grp}", "label": grp, "children": leaves,
                                 "count": f"{plural(len(comps), 'item')}, {n} {word}"})
            n = sum(1 for g in groups.values() for c in g if c["id"] in self.want)
            total = sum(len(g) for g in groups.values())
            nodes.append({"id": src, "label": src, "children": children,
                          "count": f"{plural(total, 'item')}, {n} {word}"})
        self.tree.props["nodes"] = nodes
        self.tree.props["ticked"] = sorted(self.want & self.leaves)
        self.tree.update()
        self.banner.set_visibility(bool(self.edit))
        self.tree_hint.text = ("Check the items this bundle includes" if self.edit
                               else "Installed without a prefix, such as /tdd")

    def render_plugins(self) -> None:
        self.plugin_list.clear()
        q = (self.search.value or "").lower()
        rows = [c for c in self.items.values() if c["kind"] in CONTAINERS
                and (not q or q in (c["name"] + " " + c["description"]).lower())
                and (not self.only_installed.value or self.installed(c["id"]))]
        rows.sort(key=lambda c: (c["kind"] != "bundle", c["name"]))
        with self.plugin_list:
            if not rows:
                ui.label("No plugins or bundles match.").classes("text-grey-6 q-pa-md")
            for c in rows:
                self.plugin_row(c)

    def plugin_row(self, c: dict) -> None:
        cid, st = c["id"], self.st[c["id"]][0]
        with ui.row().classes("w-full items-center no-wrap q-py-xs").style("border-bottom: 1px solid #8882"):
            cb = ui.checkbox(value=cid in self.want,
                             on_change=lambda e, cid=cid: self.on_check(cid, e.value))
            if self.edit or not self.selectable(cid):
                cb.disable()
            ui.icon("inventory_2" if c["kind"] == "bundle" else "extension").classes("text-grey-6")
            ui.label(c["name"]).classes("vault-name text-weight-medium")
            with ui.column().classes("gap-0 flex-grow").style("min-width:0"):
                ui.label(c["description"] or "").classes("vault-desc").style("white-space: normal")
                with ui.row().classes("gap-1"):
                    where = f"{c['source']}/{c['group']}" if c["kind"] == "plugin" else f"bundles/{c['name']}"
                    ui.badge(f"{c['kind']} · {plural(len(c['members']), 'item')}", color="grey").props("outline") \
                        .tooltip(where)
                    for t in self.tags(c)[1:]:
                        b = ui.badge(t["text"], color=t["color"]).props("outline")
                        if t.get("tip"):
                            b.tooltip(t["tip"])
                    if c.get("missing"):
                        ui.badge(f"{len(c['missing'])} missing", color="negative").props("outline") \
                            .tooltip(", ".join(c["missing"]))
                    if c.get("stale"):
                        ui.badge("out of date", color="warning").props("outline").tooltip(
                            "Copied agents or commands changed upstream: " + ", ".join(c["stale"])
                            + ". Edit and save the bundle to refresh them.")
            if c["kind"] == "bundle" and not self.edit:
                ui.button(icon="edit", on_click=lambda n=c["name"]: self.start_edit(n, False)) \
                    .props("flat round dense").tooltip("Edit members")
                ui.button(icon="delete", on_click=lambda n=c["name"]: self.confirm_delete(n)) \
                    .props("flat round dense color=negative").tooltip("Delete bundle")

    def render_header(self) -> None:
        self.new_btn.set_enabled(not self.edit)
        if self.edit:
            self.banner_title.text = "New bundle" if self.edit["is_new"] else f"Editing {self.edit['name']}"
            self.b_name.set_enabled(self.edit["is_new"])
            n = len(self.want)
            self.summary.text = f"{n} item(s) in bundle"
            self.save_btn.set_enabled(bool(n and self.b_name.value))
            self.apply_btn.disable()
        else:
            add, rm = self.pending()
            self.summary.text = f"{len(add)} to install, {len(rm)} to remove" if add or rm else ""
            self.apply_btn.set_enabled(bool(add or rm))

    # ---- events ------------------------------------------------------------

    def on_search(self) -> None:
        text = self.search.value or ""
        self.tree.set_filter(text)
        if text:
            self.tree.expand()
        self.render_plugins()

    def on_tick(self, e) -> None:
        ticked = {i for i in e.value if i in self.items and self.selectable(i)}
        self.want = (self.want - self.leaves) | ticked
        self.render_tree()
        self.render_header()

    def on_check(self, cid: str, value: bool) -> None:
        (self.want.add if value else self.want.discard)(cid)
        self.render()

    def on_reset(self) -> None:
        self.rescan()
        self.reset_want()
        self.render()

    def on_apply(self) -> None:
        add, rm = self.pending()
        errors = []
        for ids, fn in ((rm, core.remove), (add, core.install)):
            for cid in ids:
                try:
                    fn(self.target, self.items[cid])
                except (OSError, ValueError) as e:
                    errors.append(str(e))
        self.refresh_status()
        self.reset_want()
        self.render()
        done = len(add) + len(rm) - len(errors)
        ui.notify(f"{done} change(s) applied", type="positive" if not errors else "warning")
        for msg in errors:
            ui.notify(msg, type="negative", multi_line=True, timeout=0, close_button=True)

    def start_edit(self, name: str, is_new: bool) -> None:
        self.edit = {"name": name, "is_new": is_new}
        b = self.items.get(f"bundle:{name}")
        self.b_name.value = name
        self.b_desc.value = b["description"] if b else ""
        self.reset_want()
        self.panels.value = self.tab_skills
        self.render()

    def stop_edit(self) -> None:
        self.edit = None
        self.reset_want()
        self.render()

    def on_save(self) -> None:
        name = self.b_name.value or ""
        try:
            core.save_bundle(self.items, name, self.b_desc.value or "", sorted(self.want))
        except (OSError, ValueError) as e:
            ui.notify(str(e), type="negative", multi_line=True)
            return
        self.edit = None
        self.rescan()
        self.reset_want()
        self.panels.value = self.tab_plugins
        self.render()
        ui.notify(f"Saved bundle {name}. Check it and select Apply to install it.", type="positive")

    def confirm_delete(self, name: str) -> None:
        with ui.dialog() as dialog, ui.card():
            ui.label(f"Delete bundle {name}?").classes("text-h6")
            ui.label(f"This removes bundles/{name}/ and uninstalls it. Git keeps the history.")
            with ui.row().classes("w-full justify-end"):
                ui.button("Cancel", on_click=dialog.close).props("flat")
                ui.button("Delete", color="negative", on_click=lambda: (dialog.close(), self.delete(name)))
        dialog.open()

    def delete(self, name: str) -> None:
        try:
            core.delete_bundle(self.target, self.items, name)
        except (OSError, ValueError) as e:
            ui.notify(str(e), type="negative")
        self.rescan()
        self.reset_want()
        self.render()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", type=Path, default=Path.home() / ".claude", help="default: ~/.claude")
    ap.add_argument("--browser", action="store_true", help="open in a browser tab instead of a window")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-show", action="store_true", help="with --browser, do not open a tab")
    args = ap.parse_args()

    target = args.target.expanduser().resolve()

    def root() -> None:
        App(target).build()

    ui.run(root, title="Skill Vault", host="127.0.0.1", port=args.port, reload=False,
           native=not args.browser, window_size=(1280, 860), show=not args.no_show,
           show_welcome_message=False, favicon="🧰")


if __name__ in {"__main__", "__mp_main__"}:
    main()
