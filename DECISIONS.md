# Decisions

The per-feature decision log — newest first. One entry per finalized plan, written when
the feature lands: `/master approve` on the final stage, the end of an `/orca` run, or
`/publish`. Each entry records which review recommendations (R1, R2, …) were accepted
and which were not, when, and why — including the pain point behind each one.
Per-commit history lives in `versions/`; that is the *what*, this file is the *why*.

<!-- decisions:entries -->

## Clinical Answer — 2026-12-15
<!-- plan: docs/plans/plan.md -->
**Plan:** `docs/plans/plan.md` · **Landed via:** /master approve · **Version:** v0.2.1

**Why this feature:** A clinician needs a short evidence-based answer, the papers behind it, and the trials a patient could join now, between patients. The three parts come from different places at different speeds, the trials source is slow and often fails, and the clinician may walk away and come back the next day.

| # | Decision | Status | Why | Pain point behind it |
|---|----------|--------|-----|----------------------|
| R1 | Save each paper's reference number with it, always show that number, and remove made-up numbers from the text | ✅ Selected | auto-accepted | A doctor checks reference 5 and opens a study that has nothing to do with the claim |
| R2 | Tell Claude to use only the given extracts, name weak or mixed evidence, and say plainly when the papers don't answer; show that as its own message | ✅ Selected | auto-accepted | A doctor asks about a rarely studied drug and gets a confident answer built on loosely related papers |
| R3 | Restart the page's update checks after any retry; allow retrying studies (search, then bottom line) | ✅ Selected | auto-accepted | Retry looked dead until reload, and failed studies meant asking the question again |
| R4 | Serve the saved trials list at once when under a day old; call the service only when older or missing | ✅ Selected | auto-accepted | A doctor waits up to a minute for trials a colleague loaded two minutes earlier |
| R5 | Also send each paper's results section to Claude, within a fixed per-paper length limit | ✅ Selected | auto-accepted | The answer missed who was studied and how much the treatment helped |
| R6 | Start a retry only if that block is not already being rebuilt, flipping it to loading in the same step | ✅ Selected | auto-accepted | Opening an old answer fired two trial fetches; a double click paid Claude twice |
| R7 | When two top papers share a title, keep only the newest | ✅ Selected | auto-accepted | The same review could be listed twice and use up Claude's reading |
| R8 | Always search with the thread's first question plus the latest, and send Claude the first question too | ✅ Selected | auto-accepted | By the third follow-up the answer could be about a different treatment |
| D1 | Concurrent trials lookups for one condition share a single fetch | ✅ Selected | With a lock, a waiter would start its own 70 s attempt after the first one failed | Two cold-cache questions each calling the slow service |
| D2 | A trials retry keeps the old trials visible while it refreshes | ✅ Selected | The card shows old trials with "Refreshing trials…" instead of a blank placeholder | The trial list vanishing during a refresh |
| D3 | Thread index on `root_id` instead of the plan's `parent_id` | ✅ Selected | The thread query uses `root_id`; a `parent_id` index would serve no query | An index that costs writes and helps nothing |
