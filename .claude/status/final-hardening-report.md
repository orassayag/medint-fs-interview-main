# Final hardening report

## Removed
- Files: none. No orphaned files found; every frontend module is imported, `src/test/setup.ts` is referenced from `vite.config.ts`.
- Symbols: no dead functions or branches found. Three exports that nothing imported were made module-local (`export` keyword dropped, symbols still used in-file):
  - `frontend/src/api.ts`: `TOPICS`, `TRIALS_MAX_AGE_MS`, `AskOptions`
- Packages: none. Every npm dep is imported in `src/`, used in `vite.config.ts`, or listed in `tsconfig.node.json` (`@types/node`). Every Python requirement is imported, or used by config or the CLI (`pytest-asyncio` through `pytest.ini`, `uvicorn` as the run command, `ruff`/`mypy` as tools).
- Backend: I counted references for every top-level symbol in `backend/app` and `backend/tests`. Each one is used, and the single-reference ones are FastAPI route handlers or a pydantic `@model_validator`. Ruff (including F401/F841) was already clean.

## Lint
- Frontend `npm run lint` (oxlint): 0 errors, 0 warnings before and after. Nothing to fix.
- Backend `ruff check --line-length 110 app tests`: clean before and after. Nothing to fix.

## Types
- Frontend: added explicit `ReactNode` return types to every exported component (`Card`, `Skeleton`, `Muted`, `Failed`, `RefBadge`, `StudiesCard`, `BottomLineCard`, `HistoryList`, `QuestionForm`, `TrialsCard`, `AnswerView`) and to the default-exported `App`. `useAnswer` now returns a named `AnswerState` type. `listHistory(limit: number = 20)` now has an explicit parameter type. There was no `any` in `src/`.
- Backend: `mypy app tests` was already clean. A stricter one-off run (`--disallow-untyped-defs --disallow-incomplete-defs`, config unchanged) flagged 7 defs in `tests/test_answers.py`. The `api` fixture is now `-> AsyncIterator[ApiClient]` (alias `ApiClient = tuple[httpx.AsyncClient, FakeSummarizer]`), and the six tests that use it take `api: ApiClient`. That stricter run now reports 0 issues.

## Kept (uncertain)
- `export const POLL_INTERVAL_MS` (`frontend/src/hooks/useAnswer.ts`) and `export const TRIALS_SHOWN_FIRST` / `NO_FILTERS` stay exported because tests import them.
- `AskOptions` was unexported even though it types a parameter of the exported `askQuestion`. Callers can still pass object literals. Re-export it if a caller needs to name the type.
- knip and ts-prune were not run (npx is blocked). Unused exports were found by grep instead. vulture is not installed in `backend/.venv`, so the backend was swept by grep as well.

## Files
backend/tests/test_answers.py
frontend/src/App.tsx
frontend/src/api.ts
frontend/src/components/AnswerView.tsx
frontend/src/components/BottomLineCard.tsx
frontend/src/components/Card.tsx
frontend/src/components/HistoryList.tsx
frontend/src/components/QuestionForm.tsx
frontend/src/components/StudiesCard.tsx
frontend/src/components/TrialsCard.tsx
frontend/src/hooks/useAnswer.ts
.claude/status/final-hardening-report.md

## Checks
| Command | Result |
|---|---|
| `backend/.venv/bin/ruff check --line-length 110 app tests` | pass, all checks passed |
| `backend/.venv/bin/mypy app tests` | pass, 0 issues in 16 files |
| `backend/.venv/bin/pytest -q` | pass, 57 passed |
| `npm run lint` (frontend) | pass, exit 0, no diagnostics |
| `npm run build` (frontend) | pass, tsc -b clean, vite built |
| `npm test` (frontend, `vitest run`) | pass, 4 files / 22 tests |
