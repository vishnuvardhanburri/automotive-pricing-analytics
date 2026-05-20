# OpenRouter Hybrid + Xavira Rebrand Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebrand the Streamlit app to Vishnu/Xavira, add an MIT license, and replace Anthropic with an optional OpenRouter-powered NL→SQL assistant plus a guided fallback.

**Architecture:** Keep the existing dashboard unchanged. In the assistant tab, detect `OPENROUTER_API_KEY`; if present, call OpenRouter’s OpenAI-compatible chat completions endpoint with `model=openrouter/free`, extract a ```sql``` block, validate it (SELECT-only), execute against SQLite, and show results. If no key, run guided mode: map curated questions to query templates and fuzzy-match free text to the library.

**Tech Stack:** Python, Streamlit, SQLite, Plotly, Pandas, Requests (OpenRouter), difflib (stdlib).

---

## File Map (what changes where)

**Modify:**
- `automotive-pricing-analytics/app/app.py` — OpenRouter hybrid assistant, rebrand UI copy.
- `automotive-pricing-analytics/README.md` — rebrand + instructions for optional OpenRouter key.
- `automotive-pricing-analytics/data/generate_data.py` — rebrand header comment + company strings.
- `automotive-pricing-analytics/database/schema.sql` — rebrand header comment.
- `automotive-pricing-analytics/requirements.txt` — remove `anthropic`, add `requests`.
- `automotive-pricing-analytics/.env.example` — add OpenRouter env vars.
- `automotive-pricing-analytics/.gitignore` — ensure `.env` ignored (verify).

**Create:**
- `automotive-pricing-analytics/LICENSE` — MIT.
- `automotive-pricing-analytics/app/openrouter_client.py` — small helper to call OpenRouter.
- `automotive-pricing-analytics/app/sql_safety.py` — SQL extraction + safety validation.
- `automotive-pricing-analytics/app/guided_assistant.py` — question→SQL mapping + fuzzy match.

**Test (lightweight):**
- `automotive-pricing-analytics/app/test_sql_safety.py` — minimal tests for SQL allow/deny.

---

### Task 1: Add MIT License

**Files:**
- Create: `automotive-pricing-analytics/LICENSE`

- [ ] **Step 1: Create MIT LICENSE file**

Use the standard MIT text with:
`Copyright (c) 2026 Vishnu Vardhan Burri`

- [ ] **Step 2: Commit**

Run:
```bash
git add LICENSE
git commit -m "chore: add MIT license"
```

---

### Task 2: Rebrand Strings (Docs + UI Headers)

**Files:**
- Modify: `automotive-pricing-analytics/README.md`
- Modify: `automotive-pricing-analytics/app/app.py`
- Modify: `automotive-pricing-analytics/data/generate_data.py`
- Modify: `automotive-pricing-analytics/database/schema.sql`

- [ ] **Step 1: Update README branding**
  - Replace “Portfolio project by Steve Lopez / BigZeeke” with Vishnu + Xavira branding.
  - Update clone instructions to a placeholder repo URL if the new repo isn’t created yet:
    - `git clone https://github.com/<YOUR_GITHUB>/automotive-pricing-analytics.git`
  - Add section: “Optional AI mode via OpenRouter” (describe env vars).

- [ ] **Step 2: Update UI copy in app header**
  - Replace the subheader string from “TrakMotive …” to “Xavira Tech Labs … (demo)”.
  - Replace schema context “TrakMotive” → “Xavira Tech Labs”.

- [ ] **Step 3: Update generator + schema headers**
  - Replace author line in `generate_data.py`.
  - Replace `database/schema.sql` header comment string.

- [ ] **Step 4: Commit**

```bash
git add README.md app/app.py data/generate_data.py database/schema.sql
git commit -m "chore: rebrand project to Vishnu / Xavira"
```

---

### Task 3: Remove Anthropic Dependency + Add OpenRouter Vars

**Files:**
- Modify: `automotive-pricing-analytics/requirements.txt`
- Modify: `automotive-pricing-analytics/.env.example`

- [ ] **Step 1: Update `requirements.txt`**
  - Remove `anthropic>=...`
  - Add `requests>=2.32.0`

- [ ] **Step 2: Update `.env.example`**
Add:
```
OPENROUTER_API_KEY=your-key-here
OPENROUTER_MODEL=openrouter/free
OPENROUTER_SITE_URL=https://www.vishnuvardhanburri.in
OPENROUTER_APP_NAME=Automotive Pricing Analytics (Xavira)
```

- [ ] **Step 3: Commit**
```bash
git add requirements.txt .env.example
git commit -m "chore: replace Anthropic with OpenRouter (optional)"
```

---

### Task 4: Implement SQL Safety Helpers

**Files:**
- Create: `automotive-pricing-analytics/app/sql_safety.py`
- Create: `automotive-pricing-analytics/app/test_sql_safety.py`

- [ ] **Step 1: Create `sql_safety.py`**

Include:
- `extract_sql(text: str) -> str | None` — find first ```sql``` fenced block.
- `is_safe_sql(sql: str) -> tuple[bool, str]` — allow only `SELECT`/`WITH`, deny keywords:
  - `DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `ATTACH`, `DETACH`, `PRAGMA`, `VACUUM`, `REINDEX`, `TRUNCATE`, `CREATE`, `REPLACE`
- `ensure_limit(sql: str, default_limit: int = 50) -> str` — if final SELECT has no LIMIT, append `LIMIT 50` (safe default).

- [ ] **Step 2: Write tests**

`test_sql_safety.py` should cover:
- allows SELECT/WITH
- denies DROP/DELETE/UPDATE
- appends LIMIT when missing

- [ ] **Step 3: Run tests**

Run:
```bash
python -m pytest -q
```
If pytest isn’t installed, run the test file directly with `python app/test_sql_safety.py` (use `unittest` in stdlib to avoid new deps).

- [ ] **Step 4: Commit**

```bash
git add app/sql_safety.py app/test_sql_safety.py
git commit -m "feat: add SQL extraction + safety guardrails"
```

---

### Task 5: Implement OpenRouter Client

**Files:**
- Create: `automotive-pricing-analytics/app/openrouter_client.py`

- [ ] **Step 1: Create client**

Implement:
- `chat_completion(system: str, messages: list[dict], api_key: str, model: str) -> str`
  - POST to `https://openrouter.ai/api/v1/chat/completions`
  - Headers:
    - `Authorization: Bearer <key>`
    - `Content-Type: application/json`
    - If env vars exist:
      - `HTTP-Referer: <OPENROUTER_SITE_URL>`
      - `X-Title: <OPENROUTER_APP_NAME>`
  - Parse response JSON:
    - return `choices[0].message.content` (string)

- [ ] **Step 2: Commit**
```bash
git add app/openrouter_client.py
git commit -m "feat: add OpenRouter chat client"
```

---

### Task 6: Guided Assistant Mapping

**Files:**
- Create: `automotive-pricing-analytics/app/guided_assistant.py`
- Modify: `automotive-pricing-analytics/app/app.py`

- [ ] **Step 1: Create mapping**

In `guided_assistant.py`:
- `QUESTION_TO_SQL: dict[str, str]` mapping the most important 12–16 questions to existing SQL files or inline SQL.
  - Prefer reusing `load_sql("<file>.sql")` where possible (keep a helper that returns a filename key).
- `best_match(user_input: str, questions: list[str]) -> tuple[str | None, float]` using `difflib.SequenceMatcher` or `get_close_matches`.

- [ ] **Step 2: Integrate into app**
  - When user clicks “Run question” → run mapped SQL directly.
  - When user types input in guided mode:
    - fuzzy match to closest known question
    - if score >= threshold (e.g., 0.62) run that question’s SQL
    - else show: “Guided mode supports the library. To enable NL→SQL, set OPENROUTER_API_KEY.”

- [ ] **Step 3: Commit**
```bash
git add app/guided_assistant.py app/app.py
git commit -m "feat: guided assistant fallback (no AI key required)"
```

---

### Task 7: Integrate Hybrid LLM Mode in Streamlit App

**Files:**
- Modify: `automotive-pricing-analytics/app/app.py`

- [ ] **Step 1: Read OpenRouter env var**

Add:
- If `OPENROUTER_API_KEY` is missing → guided mode (Task 6).
- If present → LLM mode:
  - Build `api_messages` from chat history
  - Call `openrouter_client.chat_completion(...)`
  - Extract SQL via `extract_sql`
  - Validate `is_safe_sql`
  - Add LIMIT via `ensure_limit`
  - Execute and show results

- [ ] **Step 2: Update error messages**
  - If no SQL returned: show helpful assistant text and suggest a more specific question.
  - If unsafe SQL: refuse + ask user to rephrase.

- [ ] **Step 3: Manual verification**

Run:
```bash
streamlit run app/app.py
```
Verify:
- With no `OPENROUTER_API_KEY`: guided questions run and show results.
- With key present: NL query returns SQL + results.

- [ ] **Step 4: Commit**
```bash
git add app/app.py
git commit -m "feat: hybrid OpenRouter NL→SQL assistant"
```

---

### Task 8: Repo Hygiene (git remote + README links)

**Files:**
- Modify: `automotive-pricing-analytics/README.md`

- [ ] **Step 1: Remove hard-coded BigZeeke clone URL**
Replace it with your repo URL (or placeholder).

- [ ] **Step 2: (Optional) Change git remote**
Run:
```bash
git remote set-url origin https://github.com/vishnuvardhanburri/automotive-pricing-analytics.git
```
Only do this after you create the repo.

- [ ] **Step 3: Commit README adjustments (if needed)**

---

### Task 9: Verification Gate (before push)

- [ ] **Step 1: Install deps**
```bash
pip install -r requirements.txt
```

- [ ] **Step 2: Run app smoke check**
```bash
python data/generate_data.py
streamlit run app/app.py
```
Expected: dashboard loads; assistant loads; no ImportError for anthropic.

- [ ] **Step 3: Search for old branding**
```bash
rg -n "Steve Lopez|BigZeeke|stevelopez|TrakMotive" -S .
```
Expected: no matches.

---

## Notes

- We keep AI optional and “free-ish.” OpenRouter free routes may be rate-limited; guided mode ensures the demo always works.
- If you plan to deploy: Streamlit Community Cloud uses `st.secrets`. We can add a `README` section describing how to set `OPENROUTER_API_KEY` in secrets.

