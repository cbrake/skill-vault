# Best practices for AI-assisted programming

Status: first draft, 2026-12-04. Distilled from the skill libraries in this
vault. What did I miss?

This vault holds skill libraries written by people who have spent a lot of
time making coding agents do good work. Each one encodes a process: how to
decide what to build, how to prove it works, and how to keep the next change
easy. Reading them side by side, the same ideas show up again and again under
different names. Those shared ideas are the useful part, and they are what this
document collects.

The libraries are a chance to borrow the process along with the tool. A skill
file is the visible artifact of someone's workflow. Most of the practices below
were good engineering long before agents existed; agents make them matter more,
because an agent does exactly what the process asks and skips anything it
leaves out.

## Sources

| Source | Character |
| --- | --- |
| [superpowers](../third-party/superpowers/) | Strict discipline enforced with "Iron Laws." Strong on TDD, debugging, and running long autonomous plans with subagents. |
| [mattpocock-skills](../third-party/mattpocock-skills/) | Small, composable skills. Strong on alignment, domain language, module design, and writing for agents. |
| [compound-engineering](../third-party/compound-engineering/) | A brainstorm, plan, work, review, compound loop. Strong on capturing lessons and evidence-gated review. Heavy. |
| [nWave](../third-party/nwave/) | A full role-based delivery pipeline. Strong on acceptance tests, test quality, and independent verification. Very heavy. |
| [doc-driven-development](../my-skills/skills/doc-driven-development/) | My own plugin. Docs first, one active plan file, one commit per unit of work. |
| [svelte-ai-tools](../third-party/svelte-ai-tools/) | Framework-specific. A good example of pairing skills with a deterministic checker. |
| [asb-skills](../third-party/asb-skills/) | Business strategy (customer, problem, positioning, pricing). Strong on adversarial questioning and on testing skills with simulated users. |
| [human-feedback](../third-party/human-feedback/) | One skill that puts agent work on a local page for inline human review, round by round. |
| [deslop-writing](../third-party/deslop-writing/) | One skill that rewrites prose plainly. Strong on bounded loops, deterministic fact checks, and a graded rubric. |

Paths in "Sources" lines below are relative to each library's root.

## Working with AI agents

### 1. Align before you build

The most common failure is building the wrong thing well. An agent's picture of
what you want is usually thinner than it seems, so the work starts with
questions.

- Interview until nothing is silently assumed. Ask one question at a time and
  give a recommended answer with each.
- The agent looks up facts itself. It asks the human only for decisions.
- Before writing a plan, restate the problem in your own words and get
  agreement.
- Test a spec by handing it to a fresh agent with no context and asking what
  it would still need to know.
- Writing the docs first is a practical way to align: the README describes the
  finished feature, and the plan is derived from the diff.
- For a new product or a large feature, confirm who it is for and what problem
  it solves before discussing features. An agent asked to stress-test the plan
  can ask the hard questions a collaborator would avoid.

Sources: mattpocock `skills/productivity/grilling`, superpowers
`skills/brainstorming` (and `builder-check-prompt.md`), compound-engineering
`CONCEPTS.md` (Scoping synthesis), doc-driven-development `README.md`,
asb-skills `asb-problem` and `asb-rude-qa`.

### 2. Size the process to the work

Every library has a heavy path and admits it is wrong for small changes. A typo
fix needs no brainstorm, plan, and five-persona review. A change to auth,
payments, migrations, or a public interface deserves the full treatment.

- Small, reversible work ends in chat.
- A written artifact is earned by a decision a later reader needs.
- When unsure, choose the heavier tier for risky areas and the lighter tier
  everywhere else.

Sources: compound-engineering `skills/ce-plan`, `CONCEPTS.md` (Output
contract); nWave `README.md` (only DISTILL and DELIVER are required).

### 3. Keep durable state outside the context window

Conversation memory does not survive compaction or a new session. Plans,
decisions, and progress live in files and in git.

- One plan file per feature holds intent, decisions, deviations, commits, and
  review findings.
- Record each deviation from the plan with what was decided, why, and what it
  costs if wrong.
- After a compaction, trust the ledger and `git log` over recollection.
- Manage context at phase boundaries: clear between tasks, hand off with a
  written note, and compact as a last resort.

Sources: doc-driven-development `references/plan-tracking.md`, superpowers
`skills/subagent-driven-development`, mattpocock
`skills/engineering/ask-matt/PHASE-BOUNDARIES.md`.

### 4. Feedback loops set the speed limit

An agent without fast, deterministic feedback is guessing. Types, linters,
tests, and framework checkers turn guesses into a loop that converges.

- Run the relevant check after every edit and loop until it is clean.
- Keep unit tests fast so the loop stays tight.
- Treat a repo with no pre-commit hook or CI as a problem to fix first.
- Give every loop a stop condition. Iterate to fix a failing check, never to
  polish, and cap the number of passes.

Sources: mattpocock `README.md` and `skills/engineering/implement`,
svelte-ai-tools `tools/agents/svelte-file-editor.md` (autofixer loop), nWave
`nWave/skills/nw-test-design-mandates` (test time budgets), deslop-writing
`SKILL.md` (Critical rules) and `scripts/scan_tells.py`.

### 5. Evidence before claims

"Should work" is a prediction. Done means a command ran and its output was read.

- Report only commands actually run and their results.
- A check has three outcomes: pass, fail, or could not verify. The third is
  never reported as a pass.
- A destructive step needs positive evidence that it is safe. A missing error
  is not evidence.
- Verify a subagent's "success" against the diff.
- When an agent rewrites something, check mechanically that what must not
  change did not change: numbers, dates, links, paths, and code.

Sources: superpowers `skills/verification-before-completion`, nWave
`nWave/skills/nw-cross-cutting-invariants`, compound-engineering
`CODING_STANDARDS.md` (Fail toward safety), deslop-writing
`scripts/check_facts.py`.

### 6. Review independently, with evidence

An author reviewing their own work shares their own blind spots. This holds for
agents too, and it holds for several personas reasoning inside one context.

- Review in a fresh context that did not write the code and does not trust the
  implementer's report.
- Use narrow reviewers (correctness, spec compliance, security, docs) rather
  than one general pass.
- A serious finding quotes the line (`file:line`) and names a concrete
  consequence. Zero findings is a valid result.
- Fix loops have a cap. After that, a human makes the call.
- Findings left unfixed are written down somewhere durable before merge.

Sources: superpowers `skills/subagent-driven-development/task-reviewer-prompt.md`,
compound-engineering `skills/ce-code-review`, nWave `nWave/skills/nw-review`,
doc-driven-development `skills/review`, deslop-writing `SKILL.md` (fresh-agent
comparison).

### 7. Humans decide; agents inform

- A decision the user has made stays made. Later steps carry it forward and do
  not re-ask.
- An agent's recommendation becomes a requirement only when the user accepts
  it.
- The human decides when work is complete and when it ships. Commits, pushes,
  releases, and other irreversible or external actions stop for approval.
- Commit only the files the work touched, never `git add -A`.

Sources: compound-engineering `CONCEPTS.md` (Session-settled decision, Offered
work) and `skills/ce-commit`, nWave `nWave/skills/nw-human-collaboration`,
doc-driven-development `skills/release`.

### 8. Make human review cheap

The human is the slowest step in the loop, so make their review fast and
complete.

- Show a plan, report, or set of options as a readable page, and let the human
  comment beside the words they mean.
- Gather open questions into one review instead of scattering them across chat
  messages.
- Answer every note in the next round, and mark what changed.
- Close the review with a short summary: what was done, the final file, and
  the next steps.

Sources: human-feedback `SKILL.md` and `references/done.md`.

### 9. Compound what you learn

Each unit of work should make the next one easier. When a mistake teaches
something, store the lesson in the cheapest form that prevents a repeat.

1. Remove the second way of doing it.
2. Add a check (test, lint rule, CI step).
3. Add one line to the coding standards.
4. Write a note, as a last resort.

A note that has to be looked up does not stop the repeat. Notes also go stale,
so audit them. Periodically review past sessions for recurring friction and fix
the cause in instructions, docs, or scripts. Remember that every always-loaded
instruction costs every future session.

This is where platform thinking applies to AI work. A fix one engineer makes in
a chat helps once. The same fix built into the repo's checks and docs helps
every session after it.

Sources: compound-engineering `skills/ce-compound` and
`skills/ce-compound/references/form.md`, `skills/ce-retro`; mattpocock
`skills/engineering/retro`.

### 10. Write instructions for agents with care

Skills, CLAUDE.md, and agent briefs are code that runs on a model.

- State the positive target. Prohibitions draw attention to the thing avoided.
- Give each step a completion criterion that is checkable and exhaustive, which
  prevents stopping early.
- Keep inline only what every path needs, and point to detail files at the
  step that needs them.
- Put essential rules first. Hosts may truncate long skill bodies.
- State conditions rather than accumulating cases. A second finding on the same
  rule means restate the rule.
- Keep each rule in one place. Copies drift.
- Delete instructions the model already follows by default.
- Prefer a deterministic check over a written rule when the rule is mechanical.
- Test a skill by running it, and change it only in response to an observed
  failure.
- Exercise a skill with simulated users: a typical one, a terse one, an edge
  case, one the skill should turn away, and a session that dies and resumes.
  Run each in a subagent that sees only the skill file, and treat every gap it
  reports as a finding.
- Grade output against a written rubric, and test the wording of each rule
  as a variant, not only the overall process.
- Start a new skill from a known shape (interrogator, auditor, elicitor,
  drafter, decision-forcer) rather than a blank page.

Sources: mattpocock `skills/productivity/writing-for-agents`,
compound-engineering `CONCEPTS.md`, superpowers `skills/writing-skills`,
svelte-ai-tools `.agents/skills/writing-great-skills`, asb-skills
`dev-skills/exercise-asb-skill` and `dev-skills/create-asb-skill/archetypes`,
deslop-writing `references/quality-rubric.md`.

### 11. Delegate with minimal context

- A subagent gets a written brief and file pointers, not the session history.
- Pass large artifacts as files, not pasted text.
- Subagents return a short status: done, done with concerns, blocked, or needs
  context.
- Run independent problems in parallel. Run implementers that touch the same
  code one at a time.
- Choose the model per role on purpose, and remember that a cheaper model that
  takes three times the turns costs more.

Sources: superpowers `skills/subagent-driven-development` and
`skills/dispatching-parallel-agents`.

### 12. Look up current docs

Model knowledge lags real APIs. For fast-moving frameworks, check the current
docs or a version-matched tool before relying on memory.

Sources: svelte-ai-tools `CLAUDE.md` and `tools/skills/svelte-code-writer`.

## Programming in general

### 1. Test behavior through the public interface

- Write the test first and watch it fail for the right reason. A failure from a
  broken import or fixture does not count as red.
- Before writing a test, name the production change that would make it fail.
- Expected values come from the requirement, never from the code under test.
- Test through the public interface, in the language of the domain. Such tests
  survive refactoring.
- Watch for tests that pass even when the production code is deleted. A suite
  full of them is worse than no suite, because it gives false confidence.
- Mock only at system boundaries, and make fakes validate input as strictly as
  the real thing.

Sources: superpowers `skills/test-driven-development` and
`writing-good-tests.md`; nWave `nWave/skills/nw-test-design-mandates`,
`nw-sc-review-dimensions`, `nw-tdd-methodology-test-doubles`; mattpocock
`skills/engineering/tdd`.

### 2. Debug by reproducing first

- First build a fast, deterministic command that fails on the exact symptom.
  Reading code and spotting the problem is not a reproduction.
- Shrink the reproduction until every part matters.
- List a few falsifiable hypotheses and change one variable at a time.
- Find the root cause by tracing backward to where valid state first turns
  invalid. Fix the cause, with a regression test.
- After three failed fixes, stop and question the design.
- Ask what cheap log, metric, or assertion would have shown the cause sooner,
  and add it.
- Use `git bisect` for regressions.

Sources: mattpocock `skills/engineering/diagnosing-bugs`, superpowers
`skills/systematic-debugging`, compound-engineering `skills/ce-debug`.

### 3. Design deep modules

- A good module hides a lot of behavior behind a small interface.
- If deleting a module makes complexity disappear, it was a pass-through.
- The interface is the test surface.
- One implementation of an interface is a guess at a seam. Two make it real.
- Design it twice: sketch a few very different interfaces, compare them, and
  pick one with a clear reason.
- Name folders and types for domain concepts, and avoid `utils` and `helpers`.

Sources: mattpocock `skills/engineering/codebase-design` and
`DESIGN-IT-TWICE.md`, nWave `nWave/skills/nw-code-craftsmanship`.

### 4. Deliver in thin vertical slices

- Start with a walking skeleton: the thinnest real path from end to end.
- Each later slice cuts through every layer and can be demonstrated on its own.
- Make the change easy, then make the easy change.
- Use expand and contract for wide refactors so CI stays green.
- Commit each logical unit on its own.

Sources: mattpocock `skills/engineering/to-tickets`, nWave
`nWave/skills/nw-product-value-slicing`, doc-driven-development
`references/plan-tracking.md`.

### 5. Build only what is needed, and size safeguards deliberately

Add an unrequested guard, retry, option, or abstraction only when one of these
holds:

- an existing contract requires it;
- harm would happen before anyone notices;
- adding it later is expensive (stored data, shared interfaces, money,
  security).

Record what was considered and left out, with the reason.

Sources: compound-engineering `CONCEPTS.md` (Sizing test), superpowers
`skills/receiving-code-review` (YAGNI).

### 6. Make invalid states impossible

Prefer a design where the wrong thing cannot be built over a check that catches
it afterward. When several checks pile up on the same artifact, fix whatever
produces it.

Sources: nWave `nWave/skills/nw-cross-cutting-invariants`,
`nWave/skills/nw-certainty-by-construction`.

### 7. Share a domain language

Keep a short glossary of project-specific terms, with the synonyms to avoid.
Consistent names make code easier to search and reason about for people and
agents alike. Record decisions that are hard to reverse, surprising, and real
trade-offs in short ADRs.

Sources: mattpocock `skills/engineering/domain-modeling`, `GLOSSARY-FORMAT.md`,
`ADR-FORMAT.md`.

### 8. Write helpful errors and short docs

- An error message says what failed, why, and how to fix it, and reports every
  problem in one pass.
- Docs stay short. Technical detail belongs in git history.
- Write in plain language: common words, active sentences, the point first.
  Keep a technical term when a simpler word would change the claim.
- Changelog entries describe the benefit to the user.

Sources: nWave `nWave/skills/nw-code-craftsmanship`, doc-driven-development
`skills/update-docs` and `FORMAT.md`, deslop-writing
`references/plain-language-rules.md`.

## Where the sources disagree

| Question | Positions |
| --- | --- |
| How strict is test-first? | superpowers deletes code written before its test. nWave freezes an acceptance oracle before any code. mattpocock agrees seams with the user first. doc-driven-development writes tests from the docs. |
| Is refactoring part of the TDD loop? | superpowers and nWave keep it. mattpocock moves it to code review. |
| Who writes the tests? | nWave separates the test author from the implementer. The others let one agent run red, green, and refactor. |
| How many questions before building? | mattpocock sets no limit. superpowers asks one at a time behind a hard gate. compound-engineering challenges a bare assertion once and moves on. |
| Where does the human answer? | Most libraries ask in chat, one question at a time. human-feedback moves three or more open questions onto one review page. |
| How forceful should prompts be? | superpowers uses capitals and persuasion techniques deliberately. mattpocock, nWave, and svelte-ai-tools advise calm, positive wording. |
| Superseded ADRs | mattpocock deletes them because git keeps history. Common practice marks them superseded. |
| File paths in agent briefs | mattpocock avoids them because they go stale. Others cite `file:line` as evidence. Both fit: paths go in evidence, behavior goes in specs. |

My current leanings: test first wherever the seam is clear, with room for a
quick spike. Use calm wording backed by deterministic checks rather than capital
letters. Keep the review step independent even for small changes, since it is
cheap and catches the most.

## Cautions

- **Ceremony has a cost.** compound-engineering's code review alone carries
  hundreds of kilobytes of reference material, and nWave has 37 agents. Borrow
  their ideas freely, but install the heavy workflows only where the risk
  justifies them.
- **Libraries drift from their own advice.** Several teach "state conditions,
  not cases" or "avoid prohibitions" and then do otherwise. Read them as
  sources of ideas rather than as finished standards.
- **Always-loaded text is paid for on every session.** superpowers injects its
  introductory skill at every session start, and every skill description is
  loaded too; human-feedback's runs to over 200 words so that it
  triggers broadly. Install skills individually and decide on purpose what
  loads automatically.

## Next steps

- [ ] Choose a small default set of skills that implements this document, and
      install it by symlink.
- [ ] Bring doc-driven-development's README in line with its skills (`/review`
      commit prompt, `/plan` pause behavior, the commit-timing tip).
- [ ] Decide which practices become checks in my own repos, following the
      check, rule, note order above.
