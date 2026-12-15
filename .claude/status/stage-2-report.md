# Stage 2 report: trials, history, returning, filters and follow-ups

## Files
backend/app/trials.py
backend/app/answers.py
backend/app/llm.py
backend/app/main.py
backend/app/models.py
backend/app/studies.py
backend/tests/conftest.py
backend/tests/test_trials.py
backend/tests/test_answers.py
backend/tests/test_llm.py
backend/tests/test_studies.py
frontend/src/App.tsx
frontend/src/api.ts
frontend/src/components/AnswerView.tsx
frontend/src/components/AnswerView.test.tsx
frontend/src/components/BottomLineCard.tsx
frontend/src/components/HistoryList.tsx
frontend/src/components/QuestionForm.tsx
frontend/src/components/QuestionForm.test.tsx
frontend/src/components/StudiesCard.tsx
frontend/src/components/TrialsCard.tsx
frontend/src/components/TrialsCard.test.tsx
frontend/src/hooks/useAnswer.test.ts

## Summary
The trials block is now real. New answers start it as `pending`, and it runs alongside the studies-then-bottom-line chain, so the bottom line and studies never wait for it. `app/trials.py` reads `trials_cache` first and serves it with no HTTP call when it is under 24 h old. Otherwise it calls the service: 20 s timeout per attempt, 3 attempts, 1 s then 2 s backoff, a 70 s overall cap, and no retry on a 400. If every attempt fails it serves the cache marked `stale`, or reports `failed` when there is no cache. Concurrent cold-cache lookups for the same topic share a single fetch. Only `RECRUITING` trials are kept, ranked by how many question words they share. Other additions: `trials` in the retry route; a `GET /api/questions?limit=20` history route; year and study-type filters applied in the Mongo query; follow-ups with `parent_id`/`root_id`. A follow-up inherits its parent's topic and filters, searches with the thread's first question plus the latest one, and sends Claude the first question, the parent's question and the parent's bottom line with its `[n]` markers removed. `GET /api/questions/{id}` now also returns `filters`, `parent_id`, `root_id` and `thread`. Frontend: a real `TrialsCard` (fetch-time label, stale warning, old trials stay visible while a refresh runs, top 5 plus "show all"); a `HistoryList` side panel that sits under the form on mobile; a filter row in `QuestionForm`; a follow-up box and thread view in `AnswerView`; and a once-per-open trials refresh in `App` (`retry?block=trials`, then `refresh()`) when trials are failed or more than a day old.
Checks: backend `pytest` 57 passed (was 36), `ruff check --line-length 110 app tests` clean, `mypy app tests` clean. Frontend `npm test` 22 passed (was 10), `npm run build` (tsc + vite) clean, `npm run lint` (oxlint) clean. Live smoke against the real trials service, no Claude spend: four topics took 10–20 s each, sepsis recovered on its second attempt, and repeating heart failure was served from cache in 0.0 s with 0 attempts. App lifespan plus `GET /api/questions` were checked against the real DB, and the indexes were created.

## Commit message
feat(trials): resilient trials block, history, filters and follow-ups

The trials service is slow and fails a quarter of the time, so trials are
read cache-first, fetched with bounded retries, and fall back to the last
good copy labelled with its fetch time. They never hold back the other
blocks. History, paper filters and follow-up threads build on the stored
answer doc, so a returning clinician sees stored answers with no new Claude call.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>

## Key decisions
- **Least sure of:** the shape of the trials service response and the status values it uses. Checked `services/trials/server.py` and `trials.json`: `{condition, count, trials: [...]}`, 120 trials, all `RECRUITING`, fields as `data/README.md` describes. Topic is sent as a query param (`type 2 diabetes` is URL-encoded by httpx). The live smoke confirmed it end to end.
- Single-flight per topic (`TrialsService._in_flight`, shared `asyncio.Task` + `shield`): without it, two cold-cache questions for one topic would each call the service. A lock was rejected because a waiter would then start its own 70 s attempt after the holder's failure. The design table does not state single-flight, but it follows the table's "far fewer calls" intent.
- The cache stores only recruiting trials, in service order. Ranking runs per question on every read, so two questions on one topic can get different orders from the same cache.
- A trials retry flips only `status` to `pending` and keeps the old `items`/`fetched_at`, so the card shows old trials with "Refreshing trials…" rather than a skeleton.
- The page refreshes trials once per answer id per page load (a `useRef` set), on the first load where trials are `failed`, have no `fetched_at`, or are more than 24 h old. A newly asked answer loads with trials `pending`, so it is never refreshed. Stage-1 answers (trials `empty`, `fetched_at: null`) therefore get their trials filled the first time they are opened.
- **Deviation from the plan's data model:** the thread query uses `root_id`, so the index is `{root_id: 1}` (sparse). The plan's `{parent_id: 1}` index would not serve any query in this code.
- Study-type filter: a regex on `|`-separated `pub_types` labels anchored at the label boundaries, so "Clinical trial" does not match "Clinical Trial, Phase II" by prefix. With a filter set, `classify_study` names a paper by the filtered type, so a "Meta-Analysis|RCT" paper shows as an RCT under an RCT-only filter. The type filter goes in `$and` so it does not collide with the existing retraction `$not` on `pub_types`.
- A follow-up uses the parent's filters unless the request sends its own `filters`. The UI follow-up box sends none. Topic detection is skipped for follow-ups, and an unknown `parent_id` returns 404.
- `MAX_PROMPT_CHARS` was raised from 12,000 to 14,000 and the parent bottom line is capped at 800 characters. A new test keeps a maximal follow-up prompt under the cap.
- History lists follow-ups too, with an `is_follow_up` flag (an extra field beyond the plan's list) shown as an indent icon. Overall status is `pending` if any block is pending, `failed` if any block failed, else `ready`.
- `build_answer` and `run_retry` now take a `TrialsSource` (protocol) argument. `app.state.trials` holds the real `TrialsService`, and tests inject `FakeTrials` from `conftest.py`.

## Open questions
- Sizing: 23 files touched, above `MASTER_MAX_FILES_PER_STAGE`=10, because plan steps 2+3 name that many (as in stage 1). Every file is under 400 lines; the largest is `backend/app/answers.py` at 344.
- Not checked in a real browser: no 1280/375 screenshots, and no live end-to-end question through Claude, to save the shared key budget. The trials client and app startup were checked live without Claude.
- Out of scope and left alone: CLAUDE.md still says there is no test runner. Changes I did not make are present in the tree: `CLAUDE.md`, `CONVERSATION_LOG.md`, `.claude/settings.json` and `scripts/export_conversation_log.py`. They are not part of this stage and are not listed above.
