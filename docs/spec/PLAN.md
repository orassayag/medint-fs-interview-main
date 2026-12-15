# Evidence Answers for Clinicians

---

## 1. Overview — what is this?

### The problem in plain words
- A clinician, between two patients, asks a treatment question about one of four conditions: glioblastoma, type 2 diabetes, heart failure, or sepsis.
- They need three things, always in the same order on screen:
  - **Bottom line** — two to four sentences written by Claude (the language model) from the studies only.
  - **Studies** — up to eight papers out of the 10,000 stored in MongoDB (the database), each with a fixed reference number.
  - **Clinical trials** — currently recruiting trials, from an external service owned by "another team".
- The three blocks come from different sources and arrive at different times:
  - The studies are ready in under a second.
  - The bottom line takes a few seconds, because it waits for the studies and then for Claude.
  - The trials come from a deliberately hostile service: every call sleeps 4–15 seconds, a quarter of calls fail, and a tenth hang for 90 seconds.
- The clinician may wait, leave midway, or come back tomorrow — and the system has to behave correctly in each case.
- All of this on a shared $50 API budget, so every character sent to Claude costs money.

### The single most important rule in this system
- The answer is built on the server and stored in one MongoDB document, not in the browser — the page only renders that document.
- Therefore:
  - Closing the tab cancels nothing; the work continues in the background.
  - A refresh, a shared link, or coming back tomorrow — all read the same document.
  - Each block holds its own status, so slow trials never hold up the studies or the bottom line.
  - Screen order is fixed by the layout, not by whichever block finished first.

### Terms worth knowing before reading on
- **Block** — one of the three parts: `studies`, `bottom_line`, `trials`. Each has a status: `pending` (being built), `ready`, `failed`, `empty` (no results), and for the bottom line also `insufficient` (the papers don't answer the question).
- **Background task** (asyncio task) — work running inside the server process after the request has already returned to the browser.
- **Polling** — the page asks the server "what's the state?" every 1.5 seconds until all blocks are done.
- **Text index** — a MongoDB index that enables word search over title, subject terms and abstract, with a relevance score.
- **Cache** — a stored copy of the trial list per condition, so the slow service isn't hit on every question.
- **Retry** — both server-side against the trials service, and a user button on a failed block.
- **Structured output** — Claude returns JSON validated against a schema, instead of free text that needs parsing.
- **Reference number** (`ref`) — the number 1..8 Claude saw next to each paper; it is stored with the paper so `[3]` in the text always leads to the right paper.
- **Thread** — a follow-up question that builds on an earlier one, with `parent_id` and `root_id`.

---

## 2. End-to-end flow

### Stage 1 — Submitting the question and opening the document

**What happens here:**
- **Step 1 —** The clinician types a question in the form (`frontend/src/components/QuestionForm.tsx:81`) and can add filters: a year range and study types.
  - The button is locked while the question is shorter than three characters, the year range is inverted, or a request is already in flight.
  - A follow-up has no filter row — it inherits filters from the previous question.
- **Step 2 —** The browser sends `POST /api/questions` (`frontend/src/api.ts:150`).
- **Step 3 —** The server validates the body with Pydantic (`backend/app/models.py:84`):
  - Question length 3–500 characters, otherwise 422.
  - Topic, if sent, must be one of the four.
  - Years in the range 1900–2100, and `year_from` not after `year_to` (`backend/app/models.py:28`).
- **Step 4 —** If there is a `parent_id`, the server loads the previous answer (`backend/app/main.py:66`):
  - Not found → 404.
  - Found → the topic is always taken from it, and the filters are taken from it unless new ones were sent.
- **Step 5 —** For a new question with no explicit topic, the server detects the condition by keywords (`backend/app/topics.py:21`):
  - A table of regular expressions per condition, including abbreviations: `gbm`, `t2dm`, `hfref`, `septic`.
  - "Type 1 diabetes" is excluded from "type 2 diabetes" unless type 2 is stated explicitly.
  - No condition or more than one → 422 with the list of conditions, and the form shows choice buttons (`backend/app/main.py:85`).
- **Step 6 —** The server creates a document in `answers` with all three blocks `pending` (`backend/app/answers.py:60`):
  - For a follow-up, `parent_id` and `root_id` are stored (the thread root, so the chain never has to be climbed).
- **Step 7 —** The server starts a background task (`backend/app/answers.py:291`) and immediately returns `201` with the id.
  - The task is held in the `_running` set, because the event loop keeps only a weak reference, and without this a task could be garbage-collected mid-run.
- **Step 8 —** The page puts the id in the URL (`?q=<id>`) and starts polling (`frontend/src/App.tsx:38`).

**Why this way, and the reasoning behind the numbers:**
- The response returns immediately with an id and the work runs in the background — because the trials service can take over a minute, and an HTTP request must not wait on it.
- Topic detection in code rather than by Claude — it's a choice among four options, and a paid call for that is waste; when in doubt the clinician chooses.
- Minimum 3 characters — the shortest thing that could still be a question; below that it's a typo.
- Maximum 500 characters — a clinical question fits comfortably, and the cap limits how much text is stored and sent to Claude.
- Year range 1900–2100 — a safety net against absurd values; the data itself spans 1980–2026, so the form's minimum is 1980.

**Recurring questions at this stage:**
- **Q:** Why `201` with an id rather than returning the full answer in the request itself?
- **A:** Because the slow block (trials) can take up to 70 seconds. Such a request would hang, would die with the tab, and wouldn't survive a refresh.
  - **Follow-up:** So what happens if the server crashes after returning `201` and before the task finishes?
  - **A:** On the next startup `recover_interrupted` (`backend/app/answers.py:304`) turns every block still `pending` into `failed` with "Interrupted — retry", and the clinician sees a retry button instead of an endless spinner.
- **Q:** What stops a double-click on "Ask" from creating two answers?
- **A:** Only the UI — the button is locked while submitting (`frontend/src/components/QuestionForm.tsx:91`). The server itself is not idempotent (safe to repeat): two requests create two documents and two Claude calls. Room for improvement — a client-supplied idempotency key.
- **Q:** Why does a follow-up inherit the topic instead of re-detecting it?
- **A:** Because "and what about side effects?" mentions no condition, and re-detection would return 422 on every follow-up.

**Active component: MongoDB — the `answers` collection**
- Which tables: the `answers` collection, one document per question, with three sub-documents `studies` / `bottom_line` / `trials`.
- Why it's used here: it is the single source of truth — the page, the history, and returning tomorrow all read from it.
- If it breaks: the insert fails and the request returns 500; the clinician resubmits. There is no intermediate state, because the document is created in a single operation.
- At scale: one write per question is negligible; what grows is the collection itself — the `created_at_desc` index keeps history fast.
- The tradeoff not taken: building the answer in the browser and saving it in localStorage — it would die when the tab closes and wouldn't work on another machine.

**Next component:** The background task runs two tracks in parallel — studies then bottom line, and trials — and Stage 2 starts with the studies search.

### Stage 2 — Searching the studies

**What happens here:**
- **Step 1 —** Build the search text (`backend/app/answers.py:158`):
  - First question → the question itself.
  - Follow-up → the thread's first question + the latest question, because by the third question the drug name no longer appears.
- **Step 2 —** Strip filler words that don't help the search ("patients", "help", "better", "newly", "diagnosed") (`backend/app/studies.py:41`).
- **Step 3 —** Build the query (`backend/app/studies.py:89`):
  - Filter by `topic` — only papers for the chosen condition.
  - `$text` search on the text index.
  - Exclude retracted papers: `comments_corrections` containing `RetractionIn`, or `pub_types` containing `Retracted Publication`.
  - If there is a year range → a condition on `year`.
  - If there are study types → an exact regex on `pub_types` that matches a whole label between `|` separators, not a prefix (`backend/app/studies.py:82`).
- **Step 4 —** Take the 30 candidates with the highest text score (`backend/app/studies.py:198`).
- **Step 5 —** Re-rank in Python (`backend/app/studies.py:123`):
  - Remove duplicate titles (case- and punctuation-insensitive), keeping the newest year.
  - Multiply the score by a study-type weight: meta-analysis and systematic review ×1.6, randomized controlled trial (RCT) ×1.4, clinical guideline ×1.25, other clinical trial ×1.1, everything else ×1.0.
  - When the clinician filtered by a specific type, classification is restricted to that type — a paper that is both a meta-analysis and an RCT is shown as an RCT when RCTs were requested.
  - Sort by (score, year) descending, keep 8.
- **Step 6 —** Each paper gets a `ref` by position (1..8), and the block is saved as `ready`, or `empty` if nothing was found (`backend/app/answers.py:167`).
  - Query failure → `failed` with a message, and the bottom line won't run.

**Why this way, and the reasoning behind the numbers:**
- Mongo text search rather than Claude for keyword extraction — free, fast, predictable, and testable; a Claude call per question just for search costs money.
- Index weights: title 10, MeSH terms 5, abstract 1 — the title is the strongest signal of what a paper is about; MeSH terms were assigned by human indexers; the abstract is long and noisy, and without a low weight it would dominate purely by word count.
- 30 candidates — enough room for the study-type weight to pull an RCT or meta-analysis up from below the top eight, without dragging in half the collection. Roughly 4× the eight that are kept.
- 8 studies — enough to show breadth of evidence, few enough that Claude's input stays around 4k tokens.
- Weights 1.6 / 1.4 / 1.25 / 1.1 — small enough that a much better text match still wins (there's a test for this: `backend/tests/test_studies.py:65`), large enough to break a near-tie in favour of stronger evidence.
- Deduplication — 20 repeated titles in the data (updated reviews, guideline versions), and each duplicate burns a slot and Claude's reading.
- Excluding retractions in the query — there are 16 in the data, and showing one to a clinician is a correctness failure.

**Recurring questions at this stage:**
- **Q:** Why not embeddings (vector representations) for semantic search?
- **A:** It requires new infrastructure that wasn't provided (an embeddings model and a vector index) and a per-paper cost. For four conditions and 10,000 papers, topic-scoped keyword search with study-type ranking gives reasonable results and is easy to test.
  - **Follow-up:** Where does it break?
  - **A:** On synonyms and abbreviations — "TMZ" won't find "temozolomide". The next step is hybrid search: text score + vector similarity.
- **Q:** Why filter in the query rather than filtering the eight in the browser?
- **A:** Because the bottom line must be written from the filtered papers. Filtering after writing would leave text citing papers that were hidden.
- **Q:** Why does a follow-up search with the first question and not the whole thread?
- **A:** Because cost and noise would grow every turn. The first question holds the treatment name, the latest holds what's being asked now — a small, fixed context.

**Active component: MongoDB — the `articles` collection and the text index**
- Which tables: `articles`, with the index `topic_text` = `topic` (ascending) + text on `title`, `mesh_terms`, `abstract`.
- Why it's used here: `topic` as the prefix key of the text index guarantees the condition filter happens inside the index, not after it.
- If it breaks: the `studies` block is saved as `failed`, the bottom line fails with "Needs the studies first", and the trials continue regardless; the clinician clicks "retry" on the studies.
- At scale: at ×100 papers, the text score is computed over many more matches per question; the fix: Atlas Search or Elasticsearch, or partitioning by `topic`.
- The tradeoff not taken: asking Claude to extract keywords first — an extra paid call per question.

**Next component:** Once the studies are saved, the same track continues to Claude to write the bottom line.

### Stage 3 — Writing the bottom line with Claude

**What happens here:**
- **Step 1 —** Check the studies status (`backend/app/answers.py:204`):
  - `empty` → the bottom line is also `empty`, and Claude isn't called at all.
  - Not `ready` → `failed` with "Needs the studies first — retry the studies".
- **Step 2 —** Load an extract for each of the eight (`backend/app/studies.py:182`):
  - In a structured abstract: look for upper-case section headings, take `RESULTS` then `CONCLUSIONS`.
  - The conclusion is kept first; the results get whatever remains of 900 characters, cut at a word boundary.
  - In an unstructured abstract: the last 900 characters, because that's usually where the conclusion sits.
- **Step 3 —** For a follow-up, add a small context (`backend/app/answers.py:188`):
  - The first question, the previous question, and the previous bottom line — without its papers.
  - Strip the `[n]` markers from the previous bottom line, because they point at the previous answer's papers (`backend/app/llm.py:87`).
  - Truncate it to 800 characters.
- **Step 4 —** Build the prompt (`backend/app/llm.py:98`): for each paper `[ref] title (year; type)` followed by the extract.
- **Step 5 —** Send to Claude (`backend/app/llm.py:71`):
  - Model `claude-opus-5-5` (configurable via the `claude_model` setting), with `effort: low`.
  - Structured output against the schema `{answers_question, bottom_line, cited}`.
  - Output cap of 1024 tokens.
  - Server-side fallback (`fallbacks="default"`) — if the model refuses, the request moves to a fallback model instead of getting stuck.
  - System prompt: only from the given extracts, cite every claim, say explicitly when evidence is weak or conflicting, and return `answers_question: false` when the papers don't answer.
- **Step 6 —** Process the response (`backend/app/llm.py:128`):
  - Exception from Claude → `failed`.
  - `answers_question` false or empty text → `insufficient` with a fixed message, and the studies are still shown.
  - Validate citations: any number not belonging to one of the papers is removed from both the text and the list (`backend/app/llm.py:111`).
  - No valid citation left → `insufficient`.
  - Otherwise → `ready`.
- **Step 7 —** When the bottom line is ready, mark the cited papers and move them to the top of the list — but each paper's `ref` stays as is (`backend/app/studies.py:145`).

**Why this way, and the reasoning behind the numbers:**
- 900 characters per extract — about 225 tokens per paper, times 8 plus headers ≈ 4k input tokens. Full abstracts would cost roughly five times as much.
- Results + conclusion, not just conclusion — only 4,423 of 10,000 abstracts have a conclusion label, and a conclusion alone loses the numbers and who was studied.
- 800 characters for the previous bottom line — a 2–4 sentence bottom line fits, and the cap guarantees context doesn't grow as the thread lengthens.
- 1024 output tokens — 2–4 sentences inside JSON is about 300; 1024 gives headroom without allowing a runaway output that costs money.
- `effort: low` — the task is summarising given text, not deep reasoning; it saves time and money.
- `max_retries=1` on the Anthropic client (`backend/app/main.py:31`) — one retry on a transient error; more just lengthens the wait, and the clinician has a retry button.
- `MAX_PROMPT_CHARS = 14_000` (`backend/app/llm.py:11`) — not a runtime enforcement but a test guard: eight max-size papers + system prompt + thread context stay under 14,000 characters (~3.5k tokens) (`backend/tests/test_llm.py:23`).
- Estimated cost per the plan: ~4k tokens in, ~300 out, two to three cents per answer.

**Recurring questions at this stage:**
- **Q:** How do you stop Claude from making things up?
- **A:** Three layers: an instruction to work only from the extracts; an `answers_question` flag that lets the model say "I have no answer"; and a citation check in code that removes any number not leading to a real paper, and downgrades to `insufficient` when no citation remains.
  - **Follow-up:** Does that guarantee the claim is actually in the cited paper?
  - **A:** No. It guarantees the number leads to a paper Claude read, not that the sentence is faithful to it. Such a check needs an extra verification step, which wasn't built.
- **Q:** Why structured output rather than free text with a regex for citations?
- **A:** JSON validated against a schema avoids brittle parsing, and gives a clean boolean field for "doesn't answer the question".
- **Q:** Why doesn't `ref` update when the cited papers move to the top?
- **A:** Because `[5]` in the text must keep leading to paper 5 that Claude saw. Renumbering after sorting would break the link.

**Active component: Claude API**
- Which keys/topics/tables: the schema `ClaudeOutput {answers_question: bool, bottom_line: str, cited: list[int]}`; the result is written to `answers.bottom_line` and `answers.studies.items[].cited`.
- Why it's used here: it's the only part that needs natural-language synthesis across several sources.
- If it breaks: `bottom_line` becomes `failed` with "The bottom line could not be written", studies and trials are unaffected, and the retry button reruns only the bottom line.
- At scale: cost grows linearly with the number of questions, and API rate limits will hit first; the fix: a cache keyed by (normalised question, topic, filters), a cheaper model (a single setting change), and a queue with bounded concurrency.
- The tradeoff not taken: a cheaper model by default — worth considering if the budget gets tight, but that's the developer's cost decision and it's a single setting change.

**Next component:** In parallel with Stages 2–3, the trials track runs — Stage 4.

### Stage 4 — Clinical trials, in parallel and without blocking

**What happens here:**
- **Step 1 —** `build_answer` runs both tracks with `asyncio.gather` (`backend/app/answers.py:282`), so the trials don't wait for the studies and vice versa.
- **Step 2 —** Call coalescing (`backend/app/trials.py:138`):
  - If a fetch for the same condition is already running, this question waits on that fetch instead of opening a new one.
  - The wait is wrapped in `asyncio.shield`, so if one waiter is cancelled, the shared fetch continues for the rest.
- **Step 3 —** Cache first (`backend/app/trials.py:154`):
  - Read `trials_cache` by `_id = topic`.
  - Younger than 24 hours → return immediately, without calling the service.
- **Step 4 —** Stale or missing → call the service (`backend/app/trials.py:97`):
  - Per-attempt timeout: 20 seconds.
  - Up to 3 attempts, waiting one second then two between them.
  - Retry on 5xx, on timeout, and on connection error.
  - 400 or any other non-200 code below 500 → no retry, because it's our error.
  - Unreadable JSON → fail.
  - Over everything: an overall cap of 70 seconds (`asyncio.timeout`).
- **Step 5 —** Success (`backend/app/trials.py:173`):
  - Keep only trials with `status == RECRUITING`, skipping a malformed record with a log warning.
  - Write the cache (upsert) with `fetched_at` now.
- **Step 6 —** All attempts failed:
  - Stale cache exists → return it with `stale: true` and the original fetch time.
  - No cache → `failed` with "Trials are unavailable right now".
- **Step 7 —** Rank by the question (`backend/app/trials.py:72`): how many words from the question (minus stop words and condition names) appear in the title, conditions and interventions.
- **Step 8 —** Write the `trials` block to the document, including `attempts` (how many attempts it took).

**Why this way, and the reasoning behind the numbers:**
- 20 seconds per attempt — a normal call takes 4–15 seconds, so 20 covers the slowest with margin; a 90-second hang is cut after 20.
- 3 attempts — single-attempt failure probability ≈ 35% (25% 503 errors plus 10% hangs); three consecutive failures ≈ 0.35³ ≈ 4%.
- Waits of 1 then 2 seconds — failures are random and not load-related, so there's no reason to wait long; a short pause just to avoid flooding.
- 70 seconds overall — 3×20 + 1 + 2 = 63, plus a small margin; a hard cap so the block never hangs longer than about a minute.
- 24 hours for the cache — recruitment changes on a scale of days, and 24 hours matches the rule "refresh on return if a day has passed".
- Call coalescing rather than a lock — with a lock, a second waiter would start a fresh 70-second attempt after the first failed (decision D1 in `DECISIONS.md`).

**Recurring questions at this stage:**
- **Q:** Why not a single long 90-second timeout?
- **A:** Because on a hang you wait the full 90 and lose the chance to retry. 20 seconds per attempt detects a hang early and leaves time for two more attempts.
  - **Follow-up:** Then why not a shorter timeout, say 10?
  - **A:** Because a normal call can take up to 15 seconds. With 10 we'd cut healthy calls and burn attempts.
- **Q:** Is it OK to show stale trials?
- **A:** Yes, but honestly: the card says "The trials registry is not answering. Showing trials last fetched <time>" (`frontend/src/components/TrialsCard.tsx:58`). A two-day-old labelled list beats an empty block.
- **Q:** What happens when two sepsis questions arrive together and there's no cache?
- **A:** The first opens a fetch and registers in `_in_flight`; the second joins it. One call to the service, and both answers get the same list — each ranked by its own question.
  - **Follow-up:** Does that work with multiple server processes?
  - **A:** No. `_in_flight` lives in one process's memory; with several processes each one calls the service separately. The fix: a shared lock (Redis, or a Mongo document with expiry).

**Active component: the trials service + the `trials_cache` collection**
- Which keys/topics/tables: `GET /trials?condition=<topic>` on the service; in the cache one document per condition: `{_id: "<topic>", trials: [...], fetched_at: <datetime>}`, valid for 24 hours (checked in code, not a Mongo TTL).
- Why it's used here: trials aren't stored by us; the service is the source, and the cache protects both us and it.
- If it breaks: retries, then labelled stale cache, then `failed` with a retry button — and in no case do the studies and bottom line wait.
- At scale: thanks to the cache, one call per condition per day serves all users, as long as there's one process; with several processes you need shared call coalescing, and a proactive background refresh before the cache expires is possible.
- The tradeoff not taken: calling the service on every question — every question would wait up to a minute, and the other team's service would get many times more calls.

**Next component:** All blocks are written to the document, and the page — polling every 1.5 seconds — shows each block the moment it's ready (Stage 5).

### Stage 5 — Display, waiting, leaving and returning

**What happens here:**
- **Step 1 —** The page polls `GET /api/questions/{id}` every 1.5 seconds (`frontend/src/hooks/useAnswer.ts:18`):
  - Stops when all three blocks have left `pending`.
  - Transient network error → keeps polling and leaves the last answer on screen.
  - 404 → stops.
- **Step 2 —** The page always renders in the same order: bottom line, studies, trials (`frontend/src/components/AnswerView.tsx:81`):
  - Each card shows its own state: loading skeleton, content, a quiet message for `empty`/`insufficient`, or an error with a "retry" button.
  - `[n]` citations in the bottom line become badges with the same number shown next to the paper.
  - Trials show the first 5, with a "Show all" button for the rest.
  - While trials refresh, the old list stays with "Refreshing trials…" (decision D2).
- **Step 3 —** Leaving: nothing to cancel — server work continues and the document updates.
- **Step 4 —** Returning: via the history list (`GET /api/questions`) or a link with `?q=<id>`:
  - Studies and bottom line render immediately from the document, with no new Claude call.
  - If the trials failed or are older than 24 hours, the page requests a trials refresh once per opened answer (`frontend/src/App.tsx:27`, `frontend/src/api.ts:197`).
- **Step 5 —** Retry: `POST /api/questions/{id}/retry?block=...` (`backend/app/main.py:113`):
  - A single atomic operation (`find_one_and_update`) sets the block to `pending` only if it isn't already `pending` (`backend/app/answers.py:316`).
  - Retrying `studies` also claims `bottom_line`, since it runs search then bottom line.
  - Already running → 409 and nothing starts; the page treats 409 as success, since polling will show the result.
  - After every retry, the page restarts polling (`refresh()`), because it stopped when the blocks reached a final state.
- **Step 6 —** Follow-up: below the answer there's a form with `parentId`, and above the answer the thread is shown with the bottom line of each earlier question (`backend/app/answers.py:94`).

**Why this way, and the reasoning behind the numbers:**
- Polling rather than SSE or WebSocket (an open connection) — the stream would be lost on refresh and a catch-up mechanism is needed anyway; polling needs no extra protocol and survives disconnects.
- 1.5 seconds — studies are ready in under a second and the bottom line within a few seconds, so 1.5 feels live; each poll is a single document read by `_id`, very cheap.
- First 5 trials — there are about 30 per condition, too many to scan between patients.
- History of 20 by default, up to 100 — the sidebar shows the latest; the cap prevents a huge response.
- The atomic operation in retry — a double-click, two tabs, or React StrictMode running an effect twice all start one build, not two (decision R6).

**Recurring questions at this stage:**
- **Q:** The clinician returns tomorrow. What do they see?
- **A:** The bottom line and studies immediately, as they were. The trials — immediately if they're from today; otherwise the old list with "Refreshing trials…" until the refresh comes back.
  - **Follow-up:** Why not rebuild everything?
  - **A:** The papers don't change, so a rebuild only burns money on Claude. Only recruitment changes day to day.
- **Q:** Why does retry return 409 instead of just ignoring it?
- **A:** So the client knows no new build started. Our client treats it as success, but another client may decide differently.
- **Q:** How many requests does this generate?
- **A:** For each open page with an answer being built — one request every 1.5 seconds, usually no more than 10–40 requests until everything is ready, then it stops.

**Active component: browser polling + atomic operation in MongoDB**
- Which keys/topics/tables: polling reads `answers` by `_id`; retry updates `<block>.status`, `<block>.error`, `<block>.updated_at` conditioned on `status != "pending"`.
- Why it's used here: polling lets the page show each block when ready without an open connection; the atomic operation replaces a lock.
- If it breaks: if the server doesn't respond, the page keeps trying and leaves what's already shown; if the server restarted midway, stuck blocks are marked `failed` on startup.
- At scale: at ×100 active users it's hundreds of small reads per second — still reasonable with the `_id` index; beyond that move to SSE with a polling fallback.
- The tradeoff not taken: client-only double-click prevention — doesn't cover two tabs or StrictMode.

**Next component:** None — the flow ends here; a follow-up starts again from Stage 1.

---

## 3. Quick table — component, failure, and scale

| Component | If it breaks — and what we do | Scale ×10 / ×100 — and what we do |
| --------- | ----------------------------- | --------------------------------- |
| `answers` collection in MongoDB (source of truth) | Request returns 500 and the clinician resubmits; no intermediate state since the document is created in one write | One write per question is negligible; history stays fast thanks to `created_at_desc`; later a replica set for reads |
| Text index on `articles` | `studies` → `failed`, bottom line waits, trials continue; retry button on studies | At ×100 papers the text score is computed over many more matches; Atlas Search / Elasticsearch, or hybrid search with embeddings |
| Claude language model | `bottom_line` → `failed`, other blocks unaffected; retry reruns only it; server-side fallback on refusal | Cost and rate limits grow linearly; cache by normalised question, cheaper model, queue with bounded concurrency |
| Trials service + `trials_cache` | 3 attempts → labelled stale cache → `failed` with retry; never blocks another block | One call per condition per day in a single process; with several processes need shared coalescing (Redis / lock document) and proactive refresh |
| In-process background tasks (asyncio) | Crash → `pending` blocks become `failed` on startup, and the clinician clicks retry | With several processes, one process's startup marks another's live work as failed; move to a queue (Arq / Celery) or a lease with owner and expiry |
| Browser polling | Transient error → keeps polling and leaves what's shown | Hundreds of small `_id` reads per second are fine; beyond that SSE with polling fallback |

---

## 4. Main diagram — the whole flow

```mermaid
flowchart TB
    U[Clinician browser<br/>React + polling 1.5s]
    A[FastAPI<br/>POST /api/questions]
    T[Background asyncio task]
    S[Studies search<br/>text index top 30 to 8]
    C[Claude<br/>bottom line + citations]
    R[Trials lookup<br/>cache 24h, 3 tries, 70s cap]
    X[Trials service<br/>slow, 25% 503, 10% hang]
    DB[(MongoDB<br/>articles, answers, trials_cache)]
    U -->|1. ask| A
    A -->|2. insert pending doc| DB
    A -->|3. start| T
    T -->|4a. search| S
    S -->|5a. extracts| C
    T -->|4b. in parallel| R
    R -->|5b. on cache miss| X
    S --> DB
    C -->|6. write blocks| DB
    R -->|6. write block + cache| DB
    U -->|7. poll GET /api/questions/id| DB
```

---

## 5. Stack and tooling decisions — why this and not that

| Choice | What was chosen | Reasonable alternative | Why this and not that | When I'd switch |
| ------ | --------------- | ---------------------- | --------------------- | --------------- |
| Server framework | `FastAPI` | `Flask` / `Django` | Required by the brief. In hindsight a good fit: async routes, and Pydantic validation that returns 422 for free | If a built-in admin UI and ORM were needed — Django |
| Database | `MongoDB 7` | `PostgreSQL` | Required by the brief, and the papers were already loaded into it. In hindsight a good fit: an answer is a document with three nested blocks updated independently | If relationships between entities accumulated (users, teams, permissions) — Postgres |
| Data-access layer | `pymongo` with `AsyncMongoClient`, no ODM | `Beanie` / `Motor` | The async client was already opened in the provided skeleton (default). In hindsight: Motor is being deprecated, and an ODM is redundant when Pydantic already validates at the API boundary | If the number of collections and queries grew significantly — an ODM with typed models |
| Background work | `asyncio.create_task` in-process | Task queue (`Arq` / `Celery`) | Plan decision: take-home scale; a tab disconnect cancels nothing; a crash is handled by `recover_interrupted` | As soon as there's more than one server process, or work must not be lost on a crash |
| Real-time page updates | Polling every 1.5 seconds | `SSE` / `WebSocket` | Decision: a stream is lost on refresh and needs catch-up anyway; polling survives disconnects and needs no extra protocol | At tens of thousands of active users, or when the text must stream word by word |
| Search engine | Weighted Mongo text index + Python re-ranking | embeddings / Atlas Search | Decision: free, predictable, testable, no new infrastructure | When synonyms and abbreviations start missing relevant papers — hybrid search |
| LLM | `claude-opus-5-5`, `effort: low`, structured output | A cheaper model | Decision: quality in a medical answer, and two to three cents per answer fits the budget; switching is one setting | If the budget tightens, or a quality check shows a cheaper model does as well |
| Frontend package manager | `npm` (`package-lock.json`) | `pnpm` | Skeleton default; in-hindsight justification: one small project, no real savings from a shared store | If the frontend becomes a monorepo with several packages |
| Python deps | `pip` + `requirements.txt` without a lock | `uv` / `poetry` with a lockfile | Skeleton default; no good justification — installs aren't reproducible | Immediately, before any deployment — this is a point to fix |
| Containers (Docker) | `docker compose` for infrastructure only: Mongo, Mongo Express, data loader, trials service | Backend and frontend in containers too | Provided this way in the task; backend and frontend run locally with fast reload | Before deployment or CI — a `Dockerfile` for backend and frontend |
| Frontend | `Vite` + `React 19` + `TypeScript 7` | `Next.js` | Required by the brief; no need for server-side rendering in an internal clinician tool | If SEO or server rendering were needed |
| Styling | `Tailwind CSS v4` + `lucide-react`, small hand-written components | `shadcn/ui` | Decision: fits the design guidelines, and the shadcn installer isn't usable here; a few components don't justify a library | When the component count grows and dialogs and complex accessibility are needed |
| Tests | `pytest` + `pytest-asyncio`; `vitest` + Testing Library | Tests against the real service | Decision: Claude behind a Protocol with a fake implementation, the service behind `httpx.MockTransport` — free, fast tests; real Mongo on `medint_test` | If an end-to-end browser test is needed — Playwright against docker compose |
| Lint | `oxlint` on the frontend; `ruff` + `mypy` listed for Python | `eslint` | `oxlint` came with the skeleton and is fast; `ruff` and `mypy` have no config file | If custom rules oxlint doesn't support are needed |

**Questions an interviewer will ask about the stack:**
- **Q:** Why in-process background tasks and not a real queue?
- **A:** At the task's scale, a queue adds a service, a worker, and message serialisation — for a problem that doesn't exist yet. The cost is known: a crash kills work midway, and we handle that by marking blocks `failed` with a retry.
  - **Follow-up:** And what breaks when you run `uvicorn --workers 4`?
  - **A:** Two things. Trials call coalescing only works within a process. And worse: `recover_interrupted` runs on every process startup, and will mark as failed blocks another process is building at that moment. The fix: record an owner and expiry on each block, or move to a queue.
- **Q:** Why polling and not SSE?
- **A:** SSE would save requests, but on refresh or returning tomorrow you have to read the document anyway. Polling is one mechanism that covers both the waiting and the returning.
- **Q:** Why Opus and not a cheap model, with a $50 budget?
- **A:** The input is deliberately small (~4k tokens), so an answer costs two to three cents — hundreds of questions within budget. Switching to a cheap model is just a change to `claude_model` (`backend/app/config.py:16`).
- **Q:** Why no Python lockfile?
- **A:** It's the default that came with the skeleton, and there's no good justification — `>=` without a lock means two installs can get different versions. I'd move to `uv` with `uv.lock`.

---

## 6. The API — every call and what it does

| Call | What it does | Main input | Main output | Auth | Main errors |
| ---- | ------------ | ---------- | ----------- | ---- | ----------- |
| `POST /api/questions` | Creates a new answer (or follow-up) and starts building it in the background | `question` (3–500), `topic?`, `filters?` (`year_from`, `year_to`, `study_types`), `parent_id?` | `201` + `{id}` | Public — no auth | `422` — question too short/long, invalid topic, inverted years, or not exactly one condition detected (with condition list); `404` — `parent_id` doesn't exist |
| `GET /api/questions/{answer_id}` | Returns the full document with all three blocks and the thread — this is the call the page polls | id in path | `200` + `Answer` (blocks, statuses, `thread`) | Public — anyone with the id | `404` — invalid or nonexistent id |
| `POST /api/questions/{answer_id}/retry` | Reruns one block; for `studies` also the bottom line | `block` query param: `studies` / `bottom_line` / `trials` | `202` + `{id}` | Public | `404` — answer doesn't exist; `409` — block already building; `422` — invalid `block` value |
| `GET /api/questions` | History list, newest first, with an overall status | `limit` (default 20, 1–100) | `200` + `HistoryItem[]` (`status`: `pending` / `ready` / `failed`, `is_follow_up`) | Public — history shared by everyone | `422` — `limit` out of range |
| `GET /api/health` | Liveness check: how many papers there are and whether the Claude key is set | — | `200` + `{status, articles, claude_key_set}` | Public | `500` — when Mongo is unavailable |

**Notes on calls that need protection:**
- **`POST /api/questions`** — not idempotent: a double submit = two documents and two Claude calls. The only protection is the locked button in the UI. I'd add an `Idempotency-Key` header.
- **`POST /api/questions/{id}/retry`** — `POST` not `PUT` because it triggers work rather than replacing a resource. It is protected against duplicates: a single atomic operation, and the second gets 409.
- **`POST /api/questions/{id}/retry`** — returns `202` (accepted) not `200`, because the work isn't done yet; the page sees the result via polling.
- **`GET /api/questions`** — no cursor pagination, only `limit`; default 20 because that's what the sidebar shows, and a cap of 100 so the response doesn't bloat. When history grows — keyset pagination on `created_at`.
- **`GET /api/questions/{id}`** — the thread is computed in a single query (`$or` on `_id` and `root_id`) rather than climbing parent by parent, so there's no N+1 even on a long thread.
- **All calls** — no authentication and no authorisation; the interviewer accepted mocked auth, so anyone with an id can see the answer.

---

## 7. Data modelling — how each entity sits in the database

### Entity map

```mermaid
erDiagram
    ARTICLES ||--o{ ANSWERS_STUDY_ITEMS : "copied into (by pmid)"
    ANSWERS ||--|{ ANSWERS_STUDY_ITEMS : "studies.items"
    ANSWERS ||--o{ ANSWERS : "parent_id / root_id (thread)"
    TRIALS_CACHE ||--o{ ANSWERS : "trials.items copied from (by topic)"
```

- Since this is MongoDB, there's no `CREATE TABLE`; instead the document shape and `createIndex` commands are shown as the code creates them on startup (`backend/app/studies.py:49`, `backend/app/answers.py:48`).
- Relationships are by copy, not foreign keys: studies and trials are copied into the answer at build time.

---

### COLLECTION: `articles`

```js
// loaded once by scripts/load_data.py; every field a raw string except year
{
  _id: ObjectId,
  pmid: String, topic: String, title: String, abstract: String,
  journal: String, year: Int | null,
  pub_types: String, mesh_terms: String, nct_ids: String, doi: String,
  authors: String, collective_name: String, comments_corrections: String
}

db.articles.createIndex(
  { topic: 1, title: "text", mesh_terms: "text", abstract: "text" },
  { name: "topic_text", weights: { title: 10, mesh_terms: 5, abstract: 1 },
    default_language: "english" })                                  // studies search
db.articles.createIndex({ topic: 1, year: -1 }, { name: "topic_year" })  // no current query uses it
```

**Fields:**

| Field | Type | Holds | Why |
| ----- | ---- | ----- | --- |
| `_id` | `ObjectId` | Mongo internal id | Created by the loader; the app doesn't use it — linking is via `pmid` |
| `pmid` | `String` | PubMed paper id, unique | Kept as a string as in the file; used for the PubMed link and loading the extract; ⚠️ no unique index on it |
| `topic` | `String` | One of four: `glioblastoma`, `type 2 diabetes`, `heart failure`, `sepsis` | Prefix key of the text index — every search is scoped to one condition |
| `title` | `String` | Paper title | Weight 10 in search; empty is shown as "(untitled)"; used for deduplication |
| `abstract` | `String` | The abstract; if structured, section headings in upper case | Weight 1 in search; the 900-char extract is built from it; empty → "(no abstract)" |
| `journal` | `String` | Journal name | Shown next to the paper only |
| `year` | `Int` / `null` | Publication year, 1980–2026 | The only field converted to a number, so year ranges work; `null` = unknown, shown as "year unknown" and counted as 0 in sorting |
| `pub_types` | `String` | Paper-type labels separated by `\|` (e.g. `Randomized Controlled Trial\|Journal Article`) | Raw string; code parses it at runtime for classification and weight, and type filtering is a regex matching a whole label |
| `mesh_terms` | `String` | MeSH terms separated by `\|`, `*` marks a major topic | Weight 5 in search — human-indexed, so more reliable than the abstract |
| `nct_ids` | `String` | ClinicalTrials.gov registry numbers, usually empty | Loaded but unused — a future paper-to-trial link |
| `doi` | `String` | DOI, if any | Loaded but unused |
| `authors` | `String` | Authors "Surname Initials" separated by `\|` | Loaded but not shown |
| `collective_name` | `String` | A group listed as author, usually empty | Loaded but unused |
| `comments_corrections` | `String` | Links to other records in `type:pmid` format | Used to filter retractions: contains `RetractionIn` → the paper is excluded from search |

**Modelling decisions worth defending:**
- Data kept raw as loaded, parsed at runtime — so as not to touch the provided loader, and because 8 out of 30 candidates is cheap parsing.
- Excluding retractions in the query rather than via a computed field — there's no enrichment step, and the condition runs only on candidates that already passed the text index.

**Indexes:**
- **`topic_text`** — speeds up "papers for condition X matching words Y, sorted by score" (`backend/app/studies.py:198`). `topic` as prefix lets the condition filter run inside the index itself.
- **`topic_year`** — serves no query currently: a `$text` query must use the text index, so year filtering runs after it. ⚠️ This is a redundant index — remove it, or keep it only if a year-sorted list without search is added.
- **Missing: `pmid`** — `load_extracts` (`backend/app/studies.py:215`) looks up `pmid $in [...]` without an index, i.e. a scan of all 10,000 documents per bottom line. ⚠️ Add a unique index on `pmid`.

`══════════════════════════════════════════════════════════`

### COLLECTION: `answers`

```js
{
  _id: ObjectId,
  question: String, topic: String,
  filters: { year_from: Int | null, year_to: Int | null, study_types: [String] },
  parent_id: ObjectId,          // follow-ups only
  root_id: ObjectId,            // follow-ups only
  created_at: Date,
  studies:     { status, items: [{ ref, pmid, title, year, journal, study_type, cited }],
                 error, updated_at },
  bottom_line: { status, text, cited: [Int], error, updated_at },
  trials:      { status, items: [Trial], stale, fetched_at, attempts, error, updated_at }
}

db.answers.createIndex({ created_at: -1 }, { name: "created_at_desc" })        // history list
db.answers.createIndex({ root_id: 1 }, { name: "root_id", sparse: true })      // thread query
```

**Fields:**

| Field | Type | Holds | Why |
| ----- | ---- | ----- | --- |
| `_id` | `ObjectId` | Answer id, appears in the URL `?q=` | Mongo default; not easily guessable, but it's not authorisation |
| `question` | `String` | The question after `strip()`, 3–500 characters | Length enforced by Pydantic before saving |
| `topic` | `String` | One of the four conditions | Always present: chosen, detected, or inherited from the parent |
| `filters.year_from`, `filters.year_to` | `Int` / `null` | Year range the clinician requested | `null` = unbounded; stored so the answer shows how it was filtered and a follow-up inherits them |
| `filters.study_types` | `[String]` | From: `Meta-analysis`, `Systematic review`, `Randomized controlled trial`, `Guideline`, `Clinical trial`, `Review`, `Observational study`, `Case report` | Empty list = all types |
| `parent_id` | `ObjectId` | The question this one follows up | Only on follow-ups; used for Claude context and for marking in history |
| `root_id` | `ObjectId` | The first question in the thread | Stored directly so the whole thread is fetched in one query, without climbing parent to parent |
| `created_at` | `Date` | When the question was asked | Stored in UTC and read timezone-aware (`tz_aware=True`), so "a day has passed" calculations don't drift |
| `studies.status` | `String` | `pending` / `ready` / `failed` / `empty` | The page renders based on this alone |
| `studies.items[]` | `[Object]` | Up to 8: `ref`, `pmid`, `title`, `year`, `journal`, `study_type`, `cited` | Copied from `articles` at build time so the answer stays stable; `ref` fixed 1..8 as Claude saw it; `cited` marks it was cited |
| `bottom_line.status` | `String` | `pending` / `ready` / `failed` / `empty` / `insufficient` | `insufficient` is separate from `failed`: we succeeded, but the papers don't answer |
| `bottom_line.text` | `String` | The text with `[n]`, or the fixed message for `insufficient` | Stored after removing invalid citations |
| `bottom_line.cited` | `[Int]` | The `ref` numbers actually cited | Union of what's in the text and what Claude reported, after filtering |
| `trials.status` | `String` | `pending` / `ready` / `failed` / `empty` | `empty` = the service answered and there are no recruiting trials |
| `trials.items[]` | `[Trial]` | `nct_id`, `title`, `status`, `phases`, `conditions`, `interventions`, `countries`, `enrollment`, `start_date`, `summary`, `url` | Ranked by this question; a copy from the cache at build time |
| `trials.stale` | `Bool` | Whether the list came from stale cache because the service didn't answer | Triggers the "not answering" warning on the card |
| `trials.fetched_at` | `Date` / `null` | When the list was fetched from the service | `null` = never fetched; the page uses it to decide whether to refresh on return |
| `trials.attempts` | `Int` | How many attempts it took (0 = from cache) | For diagnosis — how hostile the service was |
| `*.error` | `String` / `null` | Message to the clinician when the block failed | `null` when there's no error; cleared at the start of a retry |
| `*.updated_at` | `Date` | When the block was last updated | Updated on every write to the block |

**Modelling decisions worth defending:**
- One document per answer, with three nested blocks — each block is updated separately with `$set` on its own path (`backend/app/answers.py:152`), so the two parallel tracks don't overwrite each other.
- Copying studies and trials into the answer rather than referencing them — the answer must look exactly the same tomorrow as today, and the bottom line cites this exact list.
- `root_id` alongside `parent_id` — `parent_id` for building context, `root_id` for fetching the whole thread in one query.
- No overall status field — it's computed from the three (`backend/app/answers.py:125`), so there aren't two sources of truth.

**Indexes:**
- **`created_at_desc`** — speeds up "the latest 20 answers" (`backend/app/answers.py:132`): descending sort and `limit` without sorting the whole collection.
- **`root_id` (sparse)** — speeds up "all questions in thread X" (`backend/app/answers.py:94`). `sparse` because most answers are first questions with no `root_id`, and there's no point indexing them. The second branch of the `$or` uses the `_id` index.
- **No index on `parent_id`** — no query searches by it (decision D3).
- **No index on `<block>.status`** — only `recover_interrupted` queries by it, once at startup.

`══════════════════════════════════════════════════════════`

### COLLECTION: `trials_cache`

```js
{
  _id: String,        // the topic, e.g. "sepsis"
  trials: [Trial],    // recruiting only
  fetched_at: Date
}
// no extra index: every read and write is by _id
```

**Fields:**

| Field | Type | Holds | Why |
| ----- | ---- | ----- | --- |
| `_id` | `String` | Condition name | The topic is the natural key — one document per condition, and an upsert by `_id` cannot create a duplicate |
| `trials` | `[Trial]` | Only trials with status `RECRUITING`, unranked | Ranking depends on the question, so it's done on read and not stored |
| `fetched_at` | `Date` | When the list was successfully fetched | Basis for the 24-hour check and the "last fetched" label |

**Modelling decisions worth defending:**
- Expiry is checked in code, not via a Mongo TTL index — because a stale cache is still useful as a fallback when the service doesn't answer; a TTL index would delete it exactly when it's needed.

**Indexes:**
- **`_id` only** — every read and write is by topic.

---

## 8. Python nuances — what an interviewer will ask

| Nuance | Where in the code | What the code does there | The trap — and what to say |
| ------ | ----------------- | ------------------------ | -------------------------- |
| Mutable default argument | `backend/app/llm.py:62` | Dataclasses use `field(default_factory=list)`; Pydantic models use `= []` (`backend/app/models.py:26`) | A list default is created once and shared. In the dataclass the code is correct; Pydantic copies defaults per instance, so `= []` there is safe |
| Data structure choice | `backend/app/studies.py:67` (×5) | Set intersection for labels, `set` for filler words, `dict` for dedup and `_in_flight` | Membership in a `set` is O(1) average, in a list O(n); the code never checks list membership inside a loop |
| Comprehension vs generator | `backend/app/answers.py:101` | A list from `async for` inside a comprehension; a generator inside `join` (`backend/app/studies.py:185`) | A generator is single-use; here each is consumed once |
| Decorators | `backend/app/config.py:19` | `@lru_cache` on `get_settings`; `@asynccontextmanager` for lifespan; `@app.get` routes | Without `maxsize` the cache is unbounded — here there are no arguments, so there's only one entry |
| Context managers | `backend/app/trials.py:100` | `async with asyncio.timeout(70)` wraps `async with httpx.AsyncClient` | Guarantees connection close and release even on exception and cancellation; the code orders them correctly — the overall cap on the outside |
| Exceptions | `backend/app/answers.py:174` (×4) | `except Exception` at the background-task boundary + `logger.exception`; a custom `TrialsUnavailable` exception with `attempts`; `raise ... from error` (`backend/app/trials.py:125`) | Broad catching here is deliberate: an exception in a task nobody awaits vanishes, and the block would stay `pending` forever. No bare `except:` |
| Closures and late binding | `backend/app/trials.py:143` | `lambda _: self._in_flight.pop(topic, None)` | The trap is a lambda inside a loop; here `topic` is a function parameter, not a loop variable, so no issue |
| dataclass vs Pydantic `BaseModel` | `backend/app/trials.py:40` | `TrialsResult` and `BottomLineResult` are dataclasses; everything crossing the API boundary is a `BaseModel` | Pydantic validates at runtime, dataclass doesn't — so Pydantic at boundaries, dataclass for internal results |
| Type hints | `backend/app/llm.py:54` | `Summarizer(Protocol)` and `TrialsSource(Protocol)` (`backend/app/answers.py:33`); `X \| None` everywhere | Hints aren't enforced at runtime; `mypy` is listed in `backend/requirements-dev.txt:3` but ⚠️ to fix: it has no config and no CI runs it |
| Sorting | `backend/app/studies.py:148` | `sorted` by `(not cited, ref)`; in `backend/app/studies.py:131` by `(score, year)` descending | Sort is stable, so in trials (`backend/app/trials.py:79`) a tie keeps the service's order |
| Concurrency (asyncio) | `backend/app/answers.py:285` | `asyncio.gather` for both tracks; `create_task` with a strong reference in `_running`; `asyncio.shield` for the shared fetch | A blocking call inside `async def` freezes everything; here all I/O is async (Mongo, httpx, Anthropic). ⚠️ The `_running` reference is necessary — without it a task may be GC'd |
| Entry point (`__main__`) | `scripts/load_data.py:43` | The loader runs only when executed directly | Allows importing it without it starting to load |
| File I/O | `scripts/load_data.py:28` | `with open(..., newline="", encoding="utf-8")`, reads line by line and inserts in batches of 1,000 | Explicit encoding because the default is system-dependent; `csv.field_size_limit(sys.maxsize)` because long abstracts exceed the default limit |
| Logging vs print | `backend/app/answers.py:17` | `logging.getLogger(__name__)` with `extra={...}` | ⚠️ To fix: the default format doesn't print `extra` fields, so `answer_id` and `topic` aren't visible in logs without a suitable formatter |
| Testing | `backend/tests/conftest.py:19` | A fixture that skips when Mongo is unavailable; `parametrize` (`backend/tests/test_topics.py:6`); `httpx.MockTransport` (`backend/tests/test_trials.py:41`); `FakeSummarizer` | Dependency injection via Protocol instead of `mock.patch` — no need to know where the name is looked up |
| Dependencies and environment | `backend/requirements.txt:1` | `>=` with no lock and no `requires-python` | ⚠️ To fix: installs aren't reproducible, and the code requires 3.11+ (`typing.Self`, `datetime.UTC`, `asyncio.timeout`) without saying so |
| Web framework (FastAPI) | `backend/app/main.py:101` | `Query(ge=1, le=100)` and `Field(min_length=3, max_length=500)` return 422 automatically; all routes are `async def` | A `def` route runs in a threadpool, `async def` on the loop; here there's no blocking call. No `Depends` — state lives on `app.state` (`backend/app/main.py:29`) |
| Module-level state | `backend/app/answers.py:30` | The `_running` set is shared across the whole process | Such state lives for the process lifetime and isn't shared across processes — one reason the system assumes a single process |

**Python questions that always come up:**
- **Q:** What is the GIL, and how would you parallelise this code?
- **A:** The GIL (global interpreter lock) lets only one thread run bytecode at a time. The work here is almost entirely waiting on the network — Mongo, Claude, the trials service — so `asyncio` in a single process is enough. In our code: `backend/app/answers.py:285` runs both tracks in parallel with `gather`.
  - **Follow-up:** And if the work were CPU-bound?
  - **A:** `ProcessPoolExecutor` or several processes, or move the heavy loop to numpy/C. Here the only computation — ranking 30 documents and a regex over 8 abstracts — is negligible.
- **Q:** What's the problem with `def f(items=[])`?
- **A:** The list is created once at definition and shared across all calls. In our code: `backend/app/llm.py:62`.

```python
def f(items=[]):      # shared between calls
    items.append(1)
    return items

def f(items=None):    # fix
    items = [] if items is None else items
```

  - **Follow-up:** And how does a dataclass deal with this?
  - **A:** It doesn't allow `= []` at all and raises an error; you use `field(default_factory=list)`, as in `backend/app/trials.py:43`.
- **Q:** What's the difference between `is` and `==`?
- **A:** `is` checks identity, `==` checks value. In our code: `is` is used only against `None`, e.g. `backend/app/answers.py:69`.

```python
a = 1000; b = 1000
a == b   # True
a is b   # may be False
```

  - **Follow-up:** Why does `a is b` return True for small numbers?
  - **A:** CPython pre-allocates integers from -5 to 256; it's an implementation detail and must not be relied on.
- **Q:** When `list`, `tuple`, `set`, `dict`, and what's the cost?
- **A:** List — ordered and mutable, lookup O(n); tuple — immutable; set and dict — O(1) average lookup. In our code: `backend/app/studies.py:67` intersects a label set with a tuple of labels; `_STUDY_TYPES` is a constant tuple (`backend/app/studies.py:17`).
  - **Follow-up:** Why must dict keys be hashable?
  - **A:** The key is mapped to a slot by its hash; a key that changed would change its hash and get lost inside the dict.
- **Q:** Generator vs list — why `yield`?
- **A:** A generator is lazy, constant memory, and single-pass. In our code: there's no `yield`; there's a generator expression inside `join` (`backend/app/studies.py:185`).
  - **Follow-up:** What happens when you iterate a generator twice?
  - **A:** The second pass is empty, with no error.
- **Q:** Shallow vs deep copy?
- **A:** Shallow shares inner objects, deep duplicates everything. In our code: `model_copy(update=...)` in `backend/app/studies.py:147` is shallow — safe because only a boolean field changes.

```python
a = [[1], [2]]
b = a.copy()
b[0].append(9)   # a[0] is now [1, 9] too
```

- **Q:** What is a decorator, and why `functools.wraps`?
- **A:** A function that takes a function and returns a wrapper; `wraps` preserves the name, docstring and signature. In our code: only ready-made decorators — `@lru_cache` in `backend/app/config.py:19`; the trials retry logic is written as a loop (`backend/app/trials.py:104`), not a decorator.
  - **Follow-up:** Write a retry decorator.
  - **A:** Like this:

```python
def retry(times, delay):
    def wrap(fn):
        @functools.wraps(fn)
        async def inner(*args, **kwargs):
            for attempt in range(times):
                try:
                    return await fn(*args, **kwargs)
                except httpx.TransportError:
                    if attempt == times - 1:
                        raise
                    await asyncio.sleep(delay * (attempt + 1))
        return inner
    return wrap
```

- **Q:** How do you handle errors — EAFP or LBYL?
- **A:** EAFP (try and catch) is the idiomatic style, catching the narrowest type. In our code: `parse_id` (`backend/app/answers.py:41`) tries to build an `ObjectId` and catches `InvalidId`.
  - **Follow-up:** Why is a bare `except:` dangerous?
  - **A:** It also catches `KeyboardInterrupt` and `SystemExit` and hides bugs. We have none — only `except Exception` at background-task boundaries, with logging.
- **Q:** Are type hints enforced?
- **A:** Not at runtime. In our code: Pydantic validates at the API boundary (`backend/app/models.py:84`), and `mypy` is listed but not configured.
  - **Follow-up:** Then why write them?
  - **A:** A static checker catches errors before runtime, and they document the contract — `Summarizer(Protocol)` defines exactly what a fake implementation needs.
- **Q:** What's the complexity of the core logic?
- **A:** Search is index-based and depends on the number of matches for the condition; re-ranking is O(k log k) with k=30; dedup O(k); citation validation linear in text length. Time is dominated by Claude and the service, not by computation. In our code: `backend/app/studies.py:123`.
  - **Follow-up:** Can it be faster?
  - **A:** Yes — an index on `pmid` for loading extracts (`backend/app/studies.py:215`), or fetching the abstract already in the search.
- **Q:** How did you test, and how do you fake a dependency?
- **A:** `pytest` with fixtures and `parametrize`, and injected dependencies. In our code: `FakeSummarizer` (`backend/tests/conftest.py:50`) and `httpx.MockTransport` (`backend/tests/test_trials.py:41`).
  - **Follow-up:** Where exactly do you patch?
  - **A:** Where the name is looked up, not where it's defined — `app.answers.write_bottom_line`, not `app.llm.write_bottom_line`. We don't need patching at all thanks to injection.
- **Q:** How do you manage dependencies and environment?
- **A:** A virtual environment (venv) per project, a manifest file, and a lockfile. In our code: a local venv and `backend/requirements.txt` with `>=` only — no lock.
  - **Follow-up:** Why a lockfile?
  - **A:** It pins the whole dependency tree, so every install is identical; without it a new `anthropic` release can break the server with no code change.
- **Q:** `@staticmethod` vs `@classmethod` vs a module function?
- **A:** `classmethod` receives the class (alternative constructors), `staticmethod` receives nothing. In our code: neither is used — helpers like `_now` and `parse_id` are module functions, which is simpler.
- **Q:** How does Python manage memory?
- **A:** Reference counting plus a garbage collector for cycles.
  - **Follow-up:** Can it leak?
  - **A:** Yes — unbounded caches and global lists. In our code: `_running` is cleaned up when a task ends (`backend/app/answers.py:296`), and `_in_flight` is cleaned at the end of a fetch (`backend/app/trials.py:143`).
- **Q:** What does `if __name__ == "__main__"` do?
- **A:** Runs the block only when the file is executed directly, not on import. In our code: `scripts/load_data.py:43`.
- **Q:** What are `*args` and `**kwargs`?
- **A:** Extra positional and keyword arguments. In our code: `_set_block(db, object_id, block, **fields)` (`backend/app/answers.py:152`) builds a `$set` from every field passed.
  - **Follow-up:** What's a keyword-only argument?
  - **A:** A parameter after `*` that must be passed by name. This project doesn't use them.

---

## 9. Popular interviewer questions about the project

- **Q:** Why did you build it this way, and what did you deliberately leave out?
- **A:** The Mongo document is the source of truth, and each block builds itself in the background with its own status (`backend/app/answers.py:60`). That solves waiting, leaving and returning in one go. Left out: user authentication (the interviewer accepted mocked auth), a task queue, real-time streaming, and embeddings.
  - **Follow-up:** What would change if per-user history were needed?
  - **A:** A `user_id` field on the document, a `(user_id, created_at)` index, auth on every route, and an ownership check on `GET` and retry.
- **Q:** How did you guarantee the on-screen order is always fixed?
- **A:** The layout is fixed (`frontend/src/components/AnswerView.tsx:81`), and each card renders its own status. There's a test for it: "renders the three blocks in fixed order even when studies finish first" (`frontend/src/components/AnswerView.test.tsx:40`).
- **Q:** Which edge cases did you handle, and which not?
- **A:** Handled:
  - Question with no condition or with two → manual choice.
  - Type 1 diabetes isn't counted as type 2.
  - No papers / filters that exclude everything → `empty` with no Claude call.
  - Irrelevant papers → `insufficient`.
  - Fabricated citation → removed.
  - Retractions → excluded.
  - Duplicate titles → the newest is kept.
  - Follow-up without a drug name → search with the first question.
  - Crash midway → `failed` with retry.
  - Double-click on retry → 409.
- **A:** Not handled:
  - Double submit of a new question (two documents).
  - Synonyms and abbreviations in search.
  - Faithfulness of a sentence to the cited paper.
  - A non-English question — the text index is configured for English.
- **Q:** What happens when a dependency fails midway?
- **A:** The failure stays inside its block. Trials — Stage 4. Claude — `bottom_line` becomes `failed` and the rest is intact. Mongo during search — `studies` becomes `failed` and the bottom line is marked "Needs the studies first". Each block can be rerun independently (`backend/app/answers.py:336`).
  - **Follow-up:** And is retry safe to repeat?
  - **A:** Yes — `claim_retry` (`backend/app/answers.py:316`) sets `pending` only if the block isn't already building, in one atomic operation, so two clicks start one build.
- **Q:** What happens when two people act on the same answer at once?
- **A:** Reads don't conflict. A duplicate retry is stopped with 409. The two parallel tracks write to different paths in the document (`studies.*` vs `trials.*`), so there's no overwrite. When the page is open twice, the trials refresh is sent once per tab, and the second gets 409.
- **Q:** What do the tests cover, and what not?
- **A:** 49 backend tests and 22 frontend:
  - Backend: search, extracts, ranking, retractions, filters (`backend/tests/test_studies.py`); prompt building, citations, `insufficient` (`backend/tests/test_llm.py`); cache, attempts, overall cap, call coalescing (`backend/tests/test_trials.py`); flow, retry, 409, thread, history (`backend/tests/test_answers.py`).
  - Frontend: fixed order, citations, retry, stale trials, polling that stops and resumes.
- **A:** Not covered: an end-to-end browser test against the real server, Claude answer quality (no golden question set), and running with multiple server processes. Mongo-dependent tests skip when it's not running (`backend/tests/conftest.py:26`).
- **Q:** What breaks first at ×10 and ×100?
- **A:** In order:
  - At ×10: Claude cost and its rate limits.
  - At ×10 with multiple processes: `recover_interrupted` marking another process's live work as failed, and trials call coalescing not being shared.
  - At ×100: polling from thousands of pages, and loading extracts without a `pmid` index.
  - At ×100 papers: the text search itself.
- **Q:** How is the system protected?
- **A:** Input validated by Pydantic; no SQL and no query building from strings — the user doesn't control Mongo keys; study types come from a closed list before becoming a regex (`backend/app/studies.py:82`, with `re.escape`); the Claude key is in `.env`, which isn't committed. Missing: authentication, rate limiting, and per-user cost control.
  - **Follow-up:** What's the biggest risk right now?
  - **A:** Anyone can send unlimited questions and burn the Claude budget. Rate limiting per IP or user is the first thing I'd add.
- **Q:** How would you monitor this in production?
- **A:** There are already logs for every failure (`logger.exception` at every background boundary) with `attempts` for trials. I'd add a JSON formatter so `extra` fields appear, metrics for each block's duration and outcome, token cost per answer, and the `insufficient` rate.
- **Q:** What would change if a core requirement changed — say 40 conditions instead of 4?
- **A:** Keyword condition detection (`backend/app/topics.py:9`) wouldn't hold — I'd move to classification (a small classifier or a cheap Claude) with clinician confirmation. The cache is already per topic and would grow linearly. Search doesn't change, since `topic` is already the index prefix.
- **Q:** What's the weakest part, and what would you do with more time?
- **A:** In priority order:
  1. In-process background work — move to a queue (Arq) or add an owner and expiry per block, so `recover_interrupted` doesn't hit another process and a crash doesn't lose work.
  2. Authentication and rate limiting — today anyone can burn the Claude budget and read any answer by id.
  3. Indexes — add a unique index on `pmid`, and remove `topic_year`, which serves no query.
  4. Idempotency for `POST /api/questions` with `Idempotency-Key`.
  5. A lockfile (`uv.lock`), `requires-python`, and running `ruff`, `mypy` and the tests in CI.
  6. A golden question set to check bottom-line quality, and a verification step checking each sentence is supported by the cited paper.
  7. Hybrid search with embeddings for synonyms and abbreviations.
