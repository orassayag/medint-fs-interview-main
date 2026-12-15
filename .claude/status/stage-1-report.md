## Files
.gitignore
backend/app/config.py
backend/app/main.py
backend/app/models.py
backend/app/topics.py
backend/app/studies.py
backend/app/llm.py
backend/app/answers.py
backend/pytest.ini
backend/requirements-dev.txt
backend/tests/__init__.py
backend/tests/conftest.py
backend/tests/test_topics.py
backend/tests/test_studies.py
backend/tests/test_llm.py
backend/tests/test_answers.py
frontend/package.json
frontend/package-lock.json
frontend/vite.config.ts
frontend/src/index.css
frontend/src/App.tsx
frontend/src/api.ts
frontend/src/hooks/useAnswer.ts
frontend/src/hooks/useAnswer.test.ts
frontend/src/components/Card.tsx
frontend/src/components/AnswerView.tsx
frontend/src/components/AnswerView.test.tsx
frontend/src/components/BottomLineCard.tsx
frontend/src/components/StudiesCard.tsx
frontend/src/components/TrialsCard.tsx
frontend/src/components/QuestionForm.tsx
frontend/src/test/setup.ts

## Summary
Plan step 1 is built. `POST /api/questions` detects the condition, stores an `answers` doc and starts a background task: a topic-scoped weighted text search with retractions excluded, a study-type re-rank, duplicate-title removal and fixed `ref` numbers, then a Claude bottom line built from short extracts, with a citation check and an `insufficient` outcome. The page reads `?q=<id>` and polls `GET /api/questions/{id}` every 1.5 s until every block has finished, so reloading or reopening the link shows the stored answer without a second Claude call. Each card has its own skeleton, error-with-retry, empty and insufficient state, and `POST /api/questions/{id}/retry?block=studies|bottom_line` claims the retry in one atomic step. The trials card is a placeholder.

Checks: backend `pytest` passes 36 of 36, including the Mongo integration tests against `medint_test`. `ruff check` is clean, and `mypy app tests` reports no issues. Frontend `npm test` (vitest) passes 10 of 10, `npm run build` (`tsc -b` + vite) succeeds, and `npm run lint` (oxlint) exits 0. One real Claude call was made to smoke-test the wiring. The temozolomide question returned a cited bottom line ([1]–[6], all among the 8 listed papers, cited papers listed first), and "What helps with headaches?" returned 422.

## Commit message
feat(answers): ask a question, get studies and a cited bottom line

Answers are built by a background task in the app process and stored per block,
so leaving or reloading the page never cancels work or spends a second Claude call.
Retrieval is a free Mongo text search (retractions excluded, newest copy of a
duplicated title kept); Claude reads only ~900-char results/conclusion extracts.

## Key decisions
- Least sure of: whether the installed anthropic SDK (2.21.0) supports `messages.parse` + `effort: low` + the `server-side-fallback-2026-07-01` fallback. Check: it does, but only on the beta client. `client.beta.messages.parse(..., output_config={"effort": "low"}, output_format=ClaudeOutput, fallbacks="default", betas=[...])` accepts all of them, and a live smoke call returned parsed output. `backend/app/llm.py`.
- Claude sits behind a `Summarizer` protocol (`complete(system, prompt) -> ClaudeOutput`). `write_bottom_line` does the prompt, citation check and insufficient/failed outcomes, and catches API errors to return `failed`. Tests use `FakeSummarizer` in `backend/tests/conftest.py`. The model comes from the `CLAUDE_MODEL` setting (default `claude-opus-5-5`), and the client uses `max_retries=1`.
- The bottom line re-fetches abstracts by pmid and builds extracts when it runs, instead of storing them in the answer doc. This keeps the doc small and lets `bottom_line` be retried on its own.
- Extract rules: results-type sections (`*RESULTS*`, `FINDINGS`) and conclusion sections (`*CONCLUSION*`, `INTERPRETATION`). The conclusion is kept whole when possible and the results are trimmed first. Unstructured abstracts send their last ~900 characters.
- Ranking = text score × type boost: meta-analysis or systematic review 1.6, RCT 1.4, guideline or consensus 1.25, other clinical trials 1.1, everything else 1.0. Generic question words ("help", "patients", "live", "longer", "newly diagnosed"…) are removed from the `$text` search terms. The text index is `topic_text` (topic prefix; weights title 10, mesh 5, abstract 1), plus `topic_year`. Both are created at startup.
- Topic detection adds `glioma(s)` to glioblastoma and plain `diabetes`/`diabetic` to type 2 diabetes (dropped when only type 1 is named). Without this, the plan's own check "Is temozolomide useful for high grade glioma?" would have gone to the condition chips.
- Topic 422 body: `{"detail": {"message", "matched", "topics"}}`. The frontend turns it into `TopicRequiredError` and shows condition chips that resend the question with `topic`.
- For stage 2: the trials block is created with `status: "empty"` and an error note, so polling still stops on its own. Stage 2 must create it as `pending` and fill it. `RetryBlock` is currently `studies|bottom_line`; add `trials`. `recover_interrupted` already covers all three blocks. The history list and `GET /api/questions` are not built.
- Retry claim: `studies` requires both `studies` and `bottom_line` to be not pending, and flips both to pending. `bottom_line` requires only itself. A losing claim returns 409, and the frontend treats 409 as "already running" and keeps polling. `start_background` holds task references so the loop cannot garbage-collect them. `running_tasks()` exists for tests.
- Citations: invalid numbers are removed from the text (including `[2, 12]` groups) and from `cited`. On success the studies are re-saved cited-first, with `ref` unchanged.
- The Mongo client uses `tz_aware=True`, so API datetimes end in `Z`.
- Added `backend/requirements-dev.txt` (pytest, pytest-asyncio, mypy, ruff) and `backend/pytest.ini` (asyncio auto mode). Frontend gained tailwindcss v4 + `@tailwindcss/vite`, lucide-react, vitest, Testing Library, jsdom and an `npm test` script. The vite config now imports `defineConfig` from `vitest/config`.
- Added `Card.tsx` (not in the plan's file list), which holds the shared card frame, skeleton, retry and ref-badge pieces.

## Open questions
- Size limits: this stage has 32 files, over the 10-file limit (`MASTER_MAX_FILES_PER_STAGE=10`), because the plan step itself names about 20. Scope was not cut. Every file is under 400 lines (the largest, `backend/app/answers.py`, has 205).
- The whole project scaffold (backend/, frontend/, CLAUDE.md, …) was already untracked before this stage. `## Files` lists only what this stage created or changed. Unchanged scaffold files such as `backend/requirements.txt`, `backend/app/__init__.py`, `frontend/src/main.tsx`, the tsconfigs and `frontend/index.html` also need staging, or the commit will not build.
- `ruff check` was run with `--line-length 110` and the machine's global ruff rules, because the repo has no ruff config.
- CLAUDE.md still says "No test runner is set up yet" and does not list `pytest` / `npm test`. It was left alone because it is outside this stage's files.
- Not checked: the UI in a real browser (no 1280/375 px screenshots), and the plan's manual checks for a wrong API key and for stopping the database. These two paths are covered only by unit and integration tests.
