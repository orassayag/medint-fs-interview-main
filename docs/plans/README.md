# Clinical Answer — Plan

**Spec:** README.md

## Summary

A clinician asks a treatment question about glioblastoma, type 2 diabetes, heart failure or
sepsis between patients. They need a short evidence-based answer, the papers behind it, and the
trials their patient could join now. Those three parts come from different places at different
speeds, and the trials source is slow and often fails. The clinician may wait, walk away, or come
back the next day.

We build one page where the clinician types a question and sees three blocks, always in the same
order: bottom line, studies, clinical trials. Each block fills in on its own as soon as it is
ready, with a clear placeholder until then and a clear message if it fails. Two choices shape
this:

- **The answer is saved on the server the moment the question is asked, and built there.** The
  page only reads what is saved. Leaving the page does not stop the work, and coming back (even
  the next day, from a history list or a saved link) shows the stored answer at once.
- **Claude reads only a short, trimmed extract of the best few papers** — never whole abstracts
  or the whole collection — so each answer costs a few cents and the shared budget lasts.

## Scope

**Included**
- Ask a question; the condition is detected from the wording, or the clinician picks it.
- A bottom line of a few sentences, with numbered references to the papers it used. It says
  when evidence is mixed or weak, and says plainly when the papers found don't answer the
  question — the papers are still listed.
- The papers behind it, with year, type of study, journal and a link to PubMed, each shown with
  the same number the bottom line uses. Retracted papers are never shown, and the same paper is
  never listed twice.
- Recruiting trials for the condition, best matches first, with a link to the registry. A list
  fetched in the last day is shown at once instead of asking the slow service again.
- Each block appears as soon as it is ready; trials never hold up the other two.
- Any failed block — bottom line, studies or trials — has a retry button, and the new result
  appears without reloading. If trials fail, the clinician sees the last good copy marked with
  its age.
- Leaving and returning: work continues in the background; a history list and a shareable link
  reopen any past question. Trials older than a day are refreshed on return, because "recruiting
  now" changes; the bottom line and papers are kept as they were.
- Narrow the papers by year range and type of study before asking.
- Ask follow-ups that build on the earlier questions in the same thread; however many are asked,
  they stay on the thread's original treatment.
- Unit tests for the backend rules and for the page's loading, failure and ordering behavior.

**Not included**
- Logins and per-clinician history — the interviewer said a stub is fine; one shared history.
- Searching outside the 10,000 provided papers.
- Word-by-word streaming of the bottom line — it is a few sentences; showing it whole keeps the
  page simpler.
- Reusing an earlier answer when the same question is asked again — history covers returning.
- Deployment, monitoring and scaling beyond one machine.
- Whole abstracts sent to Claude — it reads each paper's conclusion and results, capped in
  length, which keeps each answer at a few cents.

## Steps

### 1. Ask a question and get the bottom line and studies, even after leaving the page

The clinician asks a question and sees the bottom line and papers appear in order, with
placeholders while they load. Reloading or closing the page and reopening its link shows the same
answer, finished in the meantime.

- [ ] Start with the app running and the 10,000 papers loaded → Run asking "Would adding
  temozolomide to radiotherapy help a newly diagnosed glioblastoma patient live longer?" → Expect
  the page to show three blocks in order; the studies fill in first, then a bottom line of a few
  sentences whose numbered references each match a listed paper.
- [ ] Start with that answer shown → Run opening the paper beside each number cited in the
  bottom line → Expect each paper to carry the same number and to be about the claim it backs;
  no number in the text lacks a listed paper.
- [ ] Start with the app running → Run asking "Does melatonin help glioblastoma patients live
  longer?" → Expect a message that the papers found don't answer this, instead of a confident
  answer, with the papers still listed.
- [ ] Start with the app running → Run asking "Is temozolomide useful for high grade glioma?" →
  Expect no title to appear twice among the studies.
- [ ] Start with a question just asked → Run closing the tab before the bottom line appears, then
  opening the same link again → Expect the finished bottom line and studies, with no second
  request to Claude.
- [ ] Start with the app running → Run asking "What helps with headaches?" → Expect a prompt to
  pick one of the four conditions instead of an answer.
- [ ] Start with the papers loaded → Run asking a question whose best match is a retracted paper
  → Expect that paper not to appear.
- [ ] Start with Claude unreachable (wrong key) → Run asking a question → Expect the studies to
  show and the bottom line block to say it could not be written, with a retry button.
- [ ] Start with that failed bottom line and the key fixed → Run pressing retry once, without
  reloading → Expect the bottom line to appear by itself.
- [ ] Start with an answer whose studies failed (database stopped while it was built, then
  restarted) → Run pressing retry on studies → Expect the papers, then the bottom line, to fill
  in without reloading.

### 2. Clinical trials that survive a slow, failing service, plus history and returning

The trials block fills in third and never blocks the others. The clinician can reopen any past
question from a history list; old trials are refreshed.

- [ ] Start with the trials service running as provided → Run asking five questions in a row →
  Expect every answer to show trials or a clear "trials unavailable" message within about a
  minute, and the bottom line and studies never wait for trials.
- [ ] Start with one successful trials fetch for heart failure, then the trials service stopped
  → Run asking a heart failure question → Expect the last good trials, labelled with when they
  were fetched.
- [ ] Start with an answer whose trials failed → Run pressing retry → Expect trials to load
  by themselves, without reloading and without the bottom line or studies being rebuilt.
- [ ] Start with a heart failure question answered with trials a minute ago → Run asking a
  second heart failure question → Expect its trials at once, labelled with the earlier fetch
  time, and no new call to the trials service.
- [ ] Start with an answer whose trials failed → Run double-clicking retry → Expect a single
  call to the trials service.
- [ ] Start with three past questions → Run opening the history list and picking the oldest →
  Expect its stored answer at once.
- [ ] Start with an answer whose trials are more than a day old → Run reopening it → Expect the
  bottom line and studies as stored and the trials refreshed, with the new fetch time.

### 3. Narrow the papers and ask follow-ups

- [ ] Start with the app running → Run asking a type 2 diabetes question with "randomized trials
  only, 2015 or later" → Expect every listed paper to be a randomized trial from 2015 on, and the
  answer to show the filter it used.
- [ ] Start with a filter that matches no papers → Run asking → Expect "no papers match these
  filters" instead of a bottom line, and trials still shown.
- [ ] Start with an answered glioblastoma question → Run asking the follow-up "What about
  patients over 70?" → Expect the follow-up to stay on glioblastoma, show under the first
  question in the same thread, and give a bottom line that reads as an answer to the follow-up.
- [ ] Start with that thread → Run asking a third question, "And the side effects?" → Expect
  the papers and bottom line to stay about temozolomide in glioblastoma.

## DoD (Definition of Done)

1. Start with a fresh database reset and the app running → Run asking one question per condition
   → Expect four answers, each with three blocks in order; every reference in a bottom line
   points at a listed paper; every trial shown is recruiting.
2. Start with the four answers → Run reloading the page and opening each from history → Expect
   each to appear at once, with no new request to Claude.
3. Start with the page open at 1280px and at 375px wide → Run taking a screenshot of a finished
   answer and of one still loading → Expect a clean, readable layout at both widths, with
   placeholders in place of unfinished blocks.

Automated: the backend tests, the frontend tests, the type check and the linter all pass.

## Design

### Requirements

| ID | Requirement | Level | Covered by |
|----|-------------|-------|------------|
| S1 | Clinician types a treatment question about one of four conditions | must | Step 1 |
| S2 | Three blocks, "always shown in this order": bottom line, studies, clinical trials | must | Step 1 (layout), Step 2 (trials) |
| S3 | Bottom line: "a few sentences, what the studies are about and what they found", generated by Claude | must | Step 1 |
| S4 | Studies: "the papers the bottom line is based on, from the 10,000 papers in MongoDB" | must | Step 1 |
| S5 | Clinical trials: trials "recruiting now" from the trials service | must | Step 2 |
| S6 | Defined behavior when the clinician waits, leaves before completion, or returns the next day: what they see and when, what is stored, what happens on return | must | Step 1 (wait, leave), Step 2 (return, history, stale trials) |
| S7 | Treat the trials service as another team's: never modify it; tolerate its slowness and failures | must | Step 2 |
| S8 | Stack: React + TypeScript, Python FastAPI, MongoDB, Claude with the provided key | must | Steps 1–3 |
| S9 | Watch Claude spend; "decide how much text Claude really needs to read" ($50 shared cap) | must | Step 1 |
| S10 | Typed, readable Python and a clear API | must | Steps 1–3 |
| S11 | Deliberate storage and querying of the data (uncleaned PubMed rows) | must | Step 1 |
| S12 | Frontend: clear component and state structure, behavior while an answer builds, general UX | must | Steps 1–2 |
| S13 | Quality: checked own work — solid unit coverage (interviewer answer) | must | Steps 1–3 |
| S14 | Submit working code and the AI conversation in `CONVERSATION_LOG.md` | must | All steps (log kept throughout) |
| S15 | Moderate scale, reasonable performance, no obvious waste (interviewer answers) | must | Step 1 (indexes, background work) |
| S16 | Auth may be stubbed (interviewer answer) | should | Not included — one shared history |
| S17 | Narrow studies by year or type of study | should | Step 3 |
| S18 | Second question building on earlier ones | should | Step 3 |

### Key decisions

| Decision | Choice | Why | Alternatives considered |
|---|---|---|---|
| Number of steps | Three working slices, kept as written | The brief's time box is 2.5 hours, above the two-hour line that would force merging to two | Merge to two (fewer review gates, but the core flow and trials would land as one large stage) |
| Where the answer is built | `POST /api/questions` writes an `answers` doc and starts an `asyncio` task in the app process; the page polls `GET /api/questions/{id}` every 1.5 s until every block is terminal | Leaving the page cannot cancel work; reload and next-day return read the same doc; polling needs no extra protocol and survives reconnects | SSE/WebSocket stream (lost on reload, needs replay anyway); work inside the request (blocks on trials, dies with the tab); a job queue (overkill at this scale) |
| Block state | Each block is `{status: pending\|ready\|failed\|empty, …, error?, updated_at}` in one doc | The UI renders each block from its own status, so order is fixed by layout and timing never reorders it | One overall status (hides partial results) |
| Retrieval | MongoDB text index on `title` (weight 10), `mesh_terms` (5), `abstract` (1), filtered by `topic`; take 30 by text score, re-rank in Python with a study-type boost (meta-analysis/systematic review > RCT > guideline > other trials > rest), drop duplicate titles (case- and punctuation-insensitive) keeping the newest year, keep 8 | Free, fast, deterministic, testable; the topic field scopes searches; the boost favors stronger evidence for a treatment question; 20 titles repeat in the data (updated reviews, guideline versions) | Claude keyword extraction first (costs a call per question); embeddings (new infra, not provided); keep duplicates (wastes Claude's reading and a slot) |
| Retractions | Exclude rows whose `comments_corrections` contains `RetractionIn` or whose `pub_types` contains `Retracted Publication`, in the query itself | 16 retracted rows exist; showing one to a clinician is a correctness failure | Flag but show (still misleading) |
| What Claude reads | Question + for each of 8 papers: its `ref` number, title, year, type, and an extract of at most 900 characters: the abstract's `RESULTS:` section (when present) then its `CONCLUSION(S):` section, trimmed to fit; unstructured abstracts send their last 900 characters | Only 4,423 of 10,000 abstracts have a conclusion label, and conclusions alone drop the numbers and who was studied; the per-paper cap keeps input near 4k tokens | Conclusions only (misses effect sizes and populations); full abstracts (~5× the cost); titles only (too thin) |
| Model and output | `claude-opus-5-5` (setting `CLAUDE_MODEL`), `effort: low`, structured output via `client.messages.parse` with `{answers_question: bool, bottom_line: str, cited: list[int]}`; refusal fallback via the `server-side-fallback-2026-07-01` beta with `fallbacks: "default"`. About 4k tokens in and 300 out, roughly two to three cents per answer | Validated JSON means no fragile parsing; fits the $50 cap; fallback keeps a medical question from dead-ending on a refusal; a cheaper model is a one-setting change if the budget gets tight | Free-text with regex citations; cheaper model by default (a cost call the developer can make with one setting) |
| Grounding | System prompt: use only the extracts given; name mixed or weak evidence; set `answers_question: false` when the papers don't address the question. That case — or a bottom line left with no valid citation — stores `bottom_line.status = "insufficient"` with a fixed message; the studies still show | Retrieval nearly always returns 8 on-topic papers, related to the question or not; a confident answer on loosely related papers is the worst failure for a clinician | Trust the model to hedge on its own; a relevance score threshold (no reliable cut-off for text scores) |
| Citation check | Each studied paper stores its `ref` number (1..8, the number Claude saw) and the UI always shows it beside the paper, even when cited papers are listed first. Cited numbers outside the shown refs are dropped from `cited` and their `[n]` markers removed from the text | A reference number must always lead to the paper it came from, after any re-sorting | Renumber after sorting (breaks the link to the text); trust the model's numbers |
| Topic detection | Keyword/abbreviation table in Python (`glioblastoma\|gbm`, `type 2 diabetes\|t2d\|t2dm`, `heart failure\|hfref\|hfpef`, `sepsis\|septic`); request may pass `topic` explicitly; none or several → 422 with the list, UI shows condition chips | Free, predictable, testable; the clinician stays in control | Claude classification (a paid call for a four-way choice) |
| History visibility | One shared history list for everyone | The interviewer accepted stubbed auth; per-user history needs logins | Per-browser history in local storage (lost across devices, splits the shared link story) |
| Trials client | `httpx` per-attempt timeout 20 s, up to 3 attempts, 1 s then 2 s backoff, retry on 5xx/timeout/connect error, 400 not retried; overall cap 70 s | Normal calls take 4–15 s; hangs last 90 s; 25% 503s — three tries make success very likely within about a minute | One long timeout (waits 90 s on a hang); infinite retries |
| Trials cache | `trials_cache{topic, trials, fetched_at}` is read first: under 24 h old → used at once with its `fetched_at`, no service call. Older or missing → call the service; on success upsert the cache; when all attempts fail, serve the cached copy with `stale: true` and its `fetched_at`, else `failed` | Trials usually appear instantly and the other team's service gets far fewer calls; the age label keeps it honest; the day matches the refresh-on-return rule | Always call the service (every question waits up to a minute); no cache (often empty block) |
| Trial relevance | Keep `status == RECRUITING` — that is what "recruiting now" means here, labelled with the fetch time; rank by question-word overlap with title, conditions and interventions; show top 5, "show all" for the rest | ~30 trials per condition is too many to scan between patients | Show all unsorted; also count "not yet recruiting" (not joinable now) |
| Returning | Bottom line and studies are stored for good; trials older than 24 h or failed are re-fetched by `POST /api/questions/{id}/retry?block=trials`, called by the page on open | Papers are static; recruitment changes daily | Rebuild everything (wastes Claude spend) |
| Retry | `POST /api/questions/{id}/retry?block=studies\|bottom_line\|trials`. One `find_one_and_update` flips the block to `pending` only when it is not already `pending`; otherwise `409` and nothing runs. Retrying `studies` re-runs the search, then the bottom line, in that order. The page restarts its polling after any retry or trials refresh | One atomic step makes a double click, or React strict mode's double effect, start one rebuild, not two; a restart can leave studies failed; polling stopped once blocks were terminal | Client-side debounce only (does not cover two tabs or strict mode); studies not retryable (the clinician must re-ask) |
| Interrupted work | On startup, any block still `pending` becomes `failed` with "interrupted — retry" | A restart mid-answer must not leave a spinner forever | Silently re-run on startup |
| Follow-ups | `parent_id` and `root_id` on the answer doc; follow-up inherits the parent's topic and filters; retrieval text = thread's first question + latest question; Claude also gets the first question, the parent's question and the parent's bottom line (not its papers) | Small, fixed extra context however long the thread grows; the first question keeps the treatment named by the third turn | Parent question only (the drug name is gone by turn three); full conversation replay (cost grows each turn) |
| Filters | `year_from`, `year_to`, `study_types` are part of the request and the stored answer, applied in the Mongo query | The bottom line must be based on the filtered papers, so filtering after the fact would be wrong | Client-side filtering of the 8 shown |
| Styling | Tailwind CSS v4 via `@tailwindcss/vite` + `lucide-react`, small hand-written components | Follows the UI/UX guidelines' preferred stack where compatible; the shadcn installer is not usable here and a few components do not need it | shadcn/ui; plain CSS |
| Tests | Backend: `pytest` + `pytest-asyncio`; trials client against `httpx.MockTransport`; Claude behind a small protocol with a fake; Mongo-backed tests use a throwaway `medint_test` db. Frontend: `vitest` + Testing Library with fake timers | Interviewer asked for solid unit coverage; fakes keep tests free (no Claude spend) and fast | Real trials service in tests (slow, random) |

### Data model

- `articles` (existing): add indexes on startup — the weighted text index above (with
  `topic` as a prefix key so the filter is index-backed), and `{topic: 1, year: -1}`.
- `answers`: `{_id, question, topic, filters, parent_id?, root_id?, created_at, studies:
  {status, items: [{ref, pmid, title, year, journal, study_type, cited}], …}, bottom_line:
  {status: pending|ready|failed|empty|insufficient, text, cited: [int]}, trials: {status, items,
  stale, fetched_at, attempts}}`; index `{created_at: -1}` for history and `{parent_id: 1}` for
  threads.
- `trials_cache`: `{_id: topic, trials, fetched_at}`.

### API

| Method | Path | Does |
|---|---|---|
| `POST` | `/api/questions` | Body `{question, topic?, filters?, parent_id?}` → `201 {id}`; 422 when no single topic |
| `GET` | `/api/questions/{id}` | Full answer doc with per-block status (and follow-ups in the thread) |
| `GET` | `/api/questions?limit=20` | History: id, question, topic, created_at, overall status |
| `POST` | `/api/questions/{id}/retry?block=studies\|bottom_line\|trials` | `202` and re-runs one failed or stale block (`studies` also re-runs the bottom line); `409` when that block is already `pending` |

Pydantic models for every request and response; FastAPI's schema is the API contract.

### UI

Adopts `~/.claude/rules/ui-ux-guidelines.md` with Tailwind CSS v4 and lucide-react. Layout: header,
question box with condition chips and the filter row, then the answer as three fixed cards
(Bottom line, Studies, Clinical trials) each rendering from its own block status: skeleton while
pending, content when ready, a muted message for empty or insufficient ("these papers don't
answer this question"), an error line with a retry button when failed. Each paper shows its
`[ref]` badge. A history side list (stacked under the form on mobile). The answer id lives in the URL
(`?q=<id>`), so a reload or a saved link reopens it. State: one `useAnswer(id)` hook owning the
polling loop (stops when every block is terminal or the page unmounts, and exposes a `refresh()`
that restarts it after a retry); no state library.

### 1. Ask a question and get the bottom line and studies, even after leaving the page

- **Build:** `backend/app/topics.py` (topic detection), `backend/app/studies.py` (index setup,
  query with retraction filter, re-rank, duplicate-title drop, `ref` assignment, results +
  conclusion extract), `backend/app/llm.py` (grounding prompt, `messages.parse` call, citation
  check that also strips invented `[n]` markers, `insufficient` outcome, behind a `Summarizer`
  protocol), `backend/app/answers.py` (doc create, background task, startup recovery, atomic
  retry claim for `studies` and `bottom_line`), `backend/app/models.py` (Pydantic), routes in
  `main.py` including the retry route. Frontend: `src/api.ts`, `src/hooks/useAnswer.ts` (with
  `refresh()`), `src/components/{QuestionForm,AnswerView,BottomLineCard,StudiesCard,TrialsCard}.tsx`
  with the trials card as a placeholder; Tailwind setup.
- **Verify:** `backend/tests/test_topics.py` — names, abbreviations, none and two matches —
  unit. `backend/tests/test_studies.py` — results + conclusion extract within the 900-char cap
  for structured and plain abstracts, study-type boost order, retracted rows excluded, duplicate
  titles keep the newest, `ref` numbers stay attached after re-sorting — unit (+ Mongo for the
  query). `backend/tests/test_llm.py` — prompt stays under the size cap, out-of-range citations
  dropped from both `cited` and the text, `answers_question: false` or no valid citation gives
  `insufficient`, API error marks the block failed — unit with a fake client.
  `backend/tests/test_answers.py` — bottom line runs only after studies, pending blocks become
  failed on startup, retrying `studies` re-runs search then bottom line, a second retry while
  `pending` gets 409 and runs nothing — integration against `medint_test`.
  `frontend/src/components/AnswerView.test.tsx` — blocks render in fixed order whatever finishes
  first; skeleton, error, insufficient and retry states; each paper shows its stored `ref` —
  unit. `frontend/src/hooks/useAnswer.test.ts` — polling stops once all blocks are terminal and
  restarts after `refresh()` — unit with fake timers.

### 2. Clinical trials that survive a slow, failing service, plus history and returning

- **Build:** `backend/app/trials.py` (cache-first read, client with timeouts, retries, cache
  fallback, relevance ranking), trials task wired into `answers.py` running alongside studies,
  `trials` added to the retry route, history route. Frontend: real `TrialsCard`,
  `HistoryList.tsx`, stale-trials refresh on open (followed by `refresh()`), URL id.
- **Verify:** `backend/tests/test_trials.py` — cache under 24 h is served with no HTTP call;
  older cache triggers a fetch; 503 then 200 succeeds on try two; three timeouts fall back to the
  cache with `stale`; no cache gives `failed`; 400 is not retried; only recruiting trials kept;
  ranking order — unit with `httpx.MockTransport`. `backend/tests/test_answers.py` — trials
  failure does not change bottom line or studies; retry re-runs only trials; two concurrent
  trials retries start one fetch — integration. `frontend/src/components/TrialsCard.test.tsx` —
  stale label, failure with retry — unit.

### 3. Narrow the papers and ask follow-ups

- **Build:** filters in `models.py` and the `studies.py` query; `parent_id` / `root_id` handling
  in `answers.py` and `llm.py`; filter row and follow-up box in the UI, thread rendering in
  `AnswerView`.
- **Verify:** `backend/tests/test_studies.py` — year range and study-type filters applied, empty
  result gives `empty` and no Claude call — unit. `backend/tests/test_answers.py` — a third
  question's retrieval text holds the thread's first question and the latest one — integration.
  `backend/tests/test_llm.py` — follow-up prompt carries the first question, the parent question
  and bottom line but not the parent's papers — unit.
  `frontend/src/components/QuestionForm.test.tsx` — filters sent with the question — unit.
