# Skill Vault

A collection of agent skills: my own, plus third-party skill libraries tracked
as Git submodules for reference and comparison.

## My skills

The `my-skills/` directory holds my own skill repositories:

| Directory        | Source                                                              | Description                        |
| ---------------- | ------------------------------------------------------------------- | ---------------------------------- |
| `skills`         | [cbrake/skills](https://github.com/cbrake/skills)                   | Claude Code plugins for development |

## Third-party skills

The `third-party/` directory holds these submodules:

| Directory              | Source                                                                                     | Description                                                          |
| ---------------------- | ------------------------------------------------------------------------------------------ | -------------------------------------------------------------------- |
| `mattpocock-skills`    | [mattpocock/skills](https://github.com/mattpocock/skills)                                  | Matt Pocock's everyday engineering skills                            |
| `superpowers`          | [obra/superpowers](https://github.com/obra/superpowers)                                    | Skills framework and software development methodology                |
| `compound-engineering` | [EveryInc/compound-engineering-plugin](https://github.com/EveryInc/compound-engineering-plugin) | Every's Compound Engineering plugin for Claude Code, Codex, and more |
| `nwave`                | [nWave-ai/nWave](https://github.com/nWave-ai/nWave)                                        | Specialist roles and a delivery workflow from idea to working code   |
| `svelte-ai-tools`      | [sveltejs/ai-tools](https://github.com/sveltejs/ai-tools)                                  | Official Svelte MCP server and skills                                |
| `asb-skills`           | [asmartbear/asb-skills](https://github.com/asmartbear/asb-skills)                          | A Smart Bear business strategy skills: ideal customer, interviews, positioning, pricing |
| `human-feedback`       | [jasonericsiegel/human-feedback](https://github.com/jasonericsiegel/human-feedback)        | Review agent work on a local page with inline comments and reactions (fork adds a plugin manifest) |
| `deslop-writing`       | [jasonericsiegel/deslop-writing](https://github.com/jasonericsiegel/deslop-writing)        | Rewrite text in plain language without AI-sounding phrases (fork adds a plugin manifest) |
| `jezweb-claude-skills` | [jezweb/claude-skills](https://github.com/jezweb/claude-skills)                            | Production workflow plugins: Cloudflare, Shopify, WordPress, frontend, design assets, writing, and dev tools |

## Inventory

`scripts/inventory.py` lists every skill, agent, and command in the
submodules, as the starting point for comparing them:

```sh
./scripts/inventory.py   # requires uv
```

It writes `catalog/inventory.csv` (one row per component) and
`catalog/inventory.md` (counts by source and group). Rerun it after moving a
submodule to see what changed.

## Installing skills

`scripts/vault-ui.py` opens a window that lists every plugin, bundle, skill,
agent, and command with a checkbox. The Plugins & bundles tab installs whole
plugins and bundles, and the Skills tab installs single items. Check the ones
you want and select Apply:

![The Skill Vault window, showing the Plugins and Bundles tab with each plugin's description, item count, and installed status](docs/images/vault-ui.png)

```sh
./scripts/vault-ui.py                  # installs into ~/.claude
./scripts/vault-ui.py --browser        # opens a browser tab instead of a window
./scripts/vault-ui.py --target DIR     # installs into another .claude directory
```

There are three ways to install:

- **Skills, agents, and commands** install on their own, without a prefix
  (`/tdd`).
- **Plugins** from the submodules install whole, with the plugin's prefix
  (`/superpowers:brainstorming`).
- **Bundles** are plugins you assemble from skills of any source. Select New
  bundle, check its members, and save. Bundles live in `bundles/` and install
  with their own prefix (`/picks:tdd`).

Each install is a symlink into the vault, so updating a submodule updates the
installed copy. Plugins and bundles go in `~/.claude/skills`, where Claude Code
loads a folder with a `.claude-plugin/plugin.json` as a plugin. Bundles copy
agents and commands, because Claude Code does not follow a symlink to those
files; the UI marks a bundle whose copies are out of date, and saving it again
refreshes them. Remove deletes only symlinks that point into the vault.

## Commands and skills

Claude Code has merged custom commands into skills. A command
(`commands/deploy.md`) and a skill (`skills/deploy/SKILL.md`) both create
`/deploy` and accept the same frontmatter. The differences:

- A skill is a directory, so it can include scripts, templates, and reference
  files. A command is a single file.
- A skill takes precedence when both share a name.
- New work should use skills. Commands remain supported.

Either form can be invoked by the user or by Claude. Frontmatter controls
who can invoke it:

| Frontmatter                      | User can invoke | Claude can invoke |
| -------------------------------- | :-------------: | :---------------: |
| (default)                        |       yes       |        yes        |
| `disable-model-invocation: true` |       yes       |        no         |
| `user-invocable: false`          |       no        |        yes        |

Use `disable-model-invocation: true` for actions the user should always start,
such as releases, tags, deploys, or anything destructive. It also keeps the
description out of Claude's context. To block a skill without editing it, add
a `Skill(name)` deny rule in `permissions`. See the
[skills documentation](https://code.claude.com/docs/en/skills).

## Delivering skills to projects

There are two ways to get a skill from the vault into a project.

**Vendoring** copies selected skills into a repo's `.claude/skills/` directory
(or `~/.claude/skills/` for global use) and commits them there.

- Each repo upgrades on its own schedule, through a reviewed commit.
- Teammates, CI, and cloud sessions get the skills without any setup.
- Skills can be adapted to the conventions of one repo.
- No marketplace or plugin versioning to maintain.

**Bundles** group selected skills into plugins in a marketplace hosted by this
vault. A project enables the bundles it needs in `.claude/settings.json`
(`project` scope) or `.claude/settings.local.json` (`local` scope).

- One update reaches every repo that uses the bundle.
- `local` scope works in repos where committing skills is not appropriate,
  such as client or upstream repos.
- Plugins can carry hooks, subagents, commands, and MCP servers, not only
  skills.
- Enabling or disabling a bundle is a one-line settings change.

The default is vendoring. A bundle is added when a skill needs its hook or MCP
server, a repo should not contain skills, or the same set is used in many
repos.

## Tracking upstream changes

Submodules stay pinned until moved, so upstream changes can be reviewed before
they are adopted:

```sh
git -C third-party/superpowers fetch
git -C third-party/superpowers log --oneline HEAD..origin/main -- skills/
git -C third-party/superpowers diff HEAD origin/main -- skills/tdd/
git -C third-party/superpowers checkout origin/main
git add third-party/superpowers && git commit -m "Update superpowers"
```

Moving a submodule forward only makes changes visible. A change reaches a
project when the skill is copied into it again, so each skill is adopted
individually.

## Setup

Clone with submodules:

```sh
git clone --recurse-submodules <url>
```

Or, in an existing clone:

```sh
git submodule update --init
```
