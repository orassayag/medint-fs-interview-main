# Interview Mode — Plan

**Target:** the `agentic-sdlc-factory` workflow (`~/.claude/skills`), not this app.

## Summary

A 2.5-hour home task leaves no room for extra approvals. The fast automatic build stays exactly as
it is. What changes is what comes out of it: simpler code, comments that explain it, and a short
guide to present from, instead of an 800-line one.

We add one flag, `--interview`, to `/master` and `/info`. Two choices shape it:

- **Nothing blocks and nothing waits for the developer.** All the extra work runs inside the build
  and its existing final pass.
- **No new command.** Most of the parts already exist but were switched off or hard to find.

## What we learned from the last task

The build finished 64 minutes after the first message, with about 85 minutes left in the box. So
speed was not the problem; what those 85 minutes had to work with was.

| What happened | What to improve |
|---|---|
| `--comments=steps`, made for code that is explained in an interview, was never used. No next-step list mentions it. The 344-line `answers.py` has almost no comments | Turn it on with the flag |
| `/info` wrote 794 lines. Two more requests went into shortening it, and one into an English copy | One short guide, right the first time |
| The presentation needed searching for most answers | The guide says which file to open and what to say |
| `/info` found the missing `pmid` index after the build was over, and it stayed unfixed | Look for it in the final pass, and fix it there |
| The phone test passed while the titles were hard to read | Take a phone screenshot in the final pass, and fix what it shows |
| `/master --auto` refused to start because the starter files were not committed | Commit them automatically |

## Scope

**Included**
- `/master <plan> --auto --interview`: simple code, step comments, and a final pass that fixes small
  problems by itself.
- `/info --interview`: a short presentation guide.

**Not included**
- Quizzes, required reviews, refusals or any other gate.
- Changes to runs without the flag.
- `/orca`. `/master` is the command used for home tasks.

## Steps

### 1. The automatic build writes code that is easy to explain

With `--interview`, the build follows a short "simple code" list and comments each block in plain
English. It also commits the starter files first, so `--auto` can start.

- [ ] Start with a take-home repo whose starter files are uncommitted → Run
  `/master <plan> --auto --interview` → Expect one starter commit, then the build starts. Today: it
  refuses to start.
- [ ] Start with the finished build → Open any source file → Expect numbered step comments, each
  with a reason where there is a choice or a number.
- [ ] Start with the same build → Read the longest functions → Expect each to do one job, with names
  that make sense without opening another file.
- [ ] Control: Start with any other project → Run `/master <plan> --auto` → Expect no change.

### 2. The final pass fixes the small things

The final cleanup already runs by itself. With the flag it also simplifies the code, checks that
every database query has an index, and looks at the screens on desktop and phone. It fixes what is
small and safe, then re-runs the tests.

- [ ] Start with this app as submitted → Run the pass → Expect an index on `pmid` and no
  `topic_year`. Today: the lookup reads all 10,000 papers to return 8.
- [ ] Start with this app's studies list at 375px → Run the pass → Expect titles that use most of
  the width, with no label over them. Today: one or two words a line, and 2 of 8 titles are partly
  covered.
- [ ] Start with a fix that breaks a test → Run the pass → Expect the fix undone, and the problem
  named in the final message. The run still finishes.

### 3. A short guide to present from

`/info --interview` writes one guide of about 250 lines in simple words.

- [ ] Start with this repo → Run `/info --interview` → Expect a guide of at most 300 lines, with the
  six sections listed under Design. Today: 794 lines.
- [ ] Start with the guide's code tour → Open each file it names → Expect the line to show what the
  guide says it shows.
- [ ] Control: Run `/info` without the flag → Expect the full document, as before.

## DoD (Definition of Done)

1. Start with a small take-home brief → Run `/master <plan> --auto --interview`, then
   `/info --interview` → Expect a finished build and a guide, with no question asked on the way.
2. Start with this repo → Run `/info --interview` and present from it aloud for 20 minutes → Expect
   no searching for answers.
3. The `_lib` tests and skill validators pass.

## Open Questions

- Guide language — the developer — Hebrew until decided, with `--lang=en` for English.
- Step comments in the submitted code — the developer — kept. `/comment-hell` removes them.

## Design

### Key decisions

| Decision | Choice | Why | Alternatives considered |
|---|---|---|---|
| Gates | None | The time box cannot carry them | Quizzes and approval checks (the first version of this plan; too slow) |
| Where the extra work runs | In the existing build and final-pass subagents | No extra steps for the developer | New commands to run after the build |
| Comments | Reuse `--comments=steps` | Already written for this case | A new comment style |
| Guide | A short form of `/info` | Same investigation, less text | Shorten the default (it is used for other projects) |

### 1. The automatic build writes code that is easy to explain

- **Build:** parse and persist `--interview` in `master/references/plan-setup.md` and
  `master/SKILL-lib.sh` (`MASTER_INTERVIEW`). It sets `MASTER_COMMENTS=steps` and adds the list below
  to each stage brief. The starter commit runs before `master_auto_preflight`, respects `.gitignore`,
  and goes through the existing secret-staging hook. Offer the flag in `_lib/next-commands.md` as
  "Only for a home task".
- **Simple-code list**, in a new `_lib/simple-code.md`:
  - One function does one job. Split a function that needs "and" to describe it.
  - Full, plain names. No abbreviations and no clever one-liners.
  - A file reads top to bottom in the order things happen.
  - No helper, layer or pattern that has only one use.
  - Prefer the common way to do something over the smart way.
  - Every fixed number is a named constant with its reason beside it.
- **Verify:** `_lib/master-auto-preflight.test.mjs` — uncommitted starter files are committed with
  the flag and refused without it — integration.

### 2. The final pass fixes the small things

- **Build:** an interview section in `_lib/hardening-pass.md`, added to the subagent brief only with
  the flag. It lifts that pass's "no refactors" rule for the simple-code list, with behavior unchanged.
  - **Queries:** list each query with its index; add a missing one and remove an unused one. Confirm
    with the database's `explain`.
  - **Screens:** screenshots at 1280px and 375px with realistic data; fix overlaps, narrow text
    columns and cut-off text.
  - **Order:** commit the existing cleanup first, then these fixes as a second commit. If tests fail,
    only the second one is undone.
  - **Final message:** at most three lines under "Worth knowing", for what was found but not fixed.
- **Verify:** run once on a copy of this app; both `Today:` results above must change.

### 3. A short guide to present from

- **Build:** `--interview` and `--lang` in `info/SKILL.md`, with the shape in a new
  `info/references/interview-template.md`. It writes `docs/pre-plans/interview-guide.md`, which is
  private and not committed. Sections:
  1. **The project in one minute** — words to say aloud.
  2. **The flow in 5 steps** — one or two sentences each, and one diagram.
  3. **Code tour** — 6 to 8 stops in the order of a real request: the file and line to open, what it
     does, why it is built that way.
  4. **Five decisions** — what was chosen, the main alternative, why. A choice made by the AI or by
     default says so, so nothing is claimed that cannot be defended.
  5. **Weak points** — what is missing, and what to do about it with more time.
  6. **Ten likely questions** — answers of two or three short sentences, with the file and line.
- **Verify:** one run on this repo: line count, all six sections, and every file reference checked.

### Size

| Step | Size | Why |
|---|---|---|
| 1 | S | One flag, one short list, one automatic commit |
| 2 | M | New checks inside an existing pass |
| 3 | S | One new template for an existing command |
