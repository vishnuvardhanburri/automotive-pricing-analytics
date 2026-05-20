# Automotive Pricing Analytics — OpenRouter Hybrid + Xavira Rebrand (Design)

Date: 2026-05-21

## Context

This repository is a Streamlit + SQLite pricing analytics demo app with:

1. A dashboard tab (SQL library + Plotly visuals)
2. An assistant tab that currently uses Anthropic Claude for NL → SQL

Goal: rebrand the project to **Vishnu Vardhan Burri / Xavira Tech Labs**, add a license, and replace paid Anthropic usage with a **hybrid assistant** that uses **OpenRouter free routing** when an API key exists.

## Goals

1. Replace any incorrect author/credit strings with Vishnu branding.
2. Keep the assistant experience “premium” without requiring paid LLM access.
3. Make LLM usage optional and controlled by env vars (no key = no network calls).
4. Add an OSS license file.

## Non-Goals

1. No major schema rewrites or new datasets.
2. No Docker/CI/workflow work in this change (can be a follow-up).
3. No change to the core dashboard queries unless required for assistant fallback.

## Proposed Behavior

### Branding

- UI header/subheader: replace “TrakMotive” branding with **Xavira Tech Labs** (positioned as a simulation/demo).
- Replace “Steve Lopez / BigZeeke” references in:
  - README
  - `app/app.py` header docstring
  - `data/generate_data.py` header docstring
  - `database/schema.sql` header comment

### Assistant: Hybrid Mode

Assistant runs in one of two modes:

1. **LLM mode (OpenRouter)**
   - Enabled when `OPENROUTER_API_KEY` exists (env var or Streamlit secrets).
   - Uses OpenAI-compatible endpoint:
     - `POST https://openrouter.ai/api/v1/chat/completions`
   - Uses model `openrouter/free` by default (configurable via `OPENROUTER_MODEL`).
   - Sends a system prompt containing:
     - Schema context
     - SQLite rules
     - Safety constraints (SELECT-only, LIMIT on raw rows)
   - Parses the response for a ```sql``` fenced block.
   - Validates SQL:
     - Must start with `SELECT` or `WITH`
     - Must not contain dangerous keywords (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `ATTACH`, `PRAGMA`, etc.)
     - If no LIMIT is present and the query returns raw rows, force-append `LIMIT 50` (or reject).
   - Executes SQL against local SQLite database and shows results + explanation.

2. **Guided mode (no LLM)**
   - Default when no `OPENROUTER_API_KEY` is configured.
   - The left-side “Question Library” remains the primary interaction:
     - Clicking a question runs a mapped SQL query template and returns results.
   - For typed free-text input:
     - Attempt fuzzy-match the input to the closest known question (difflib).
     - If no good match: show a helpful message that guided mode supports the library, and LLM mode requires `OPENROUTER_API_KEY`.

### Environment Variables

- `OPENROUTER_API_KEY` (optional): enables LLM mode.
- `OPENROUTER_MODEL` (optional, default `openrouter/free`)
- `OPENROUTER_SITE_URL` (optional) and `OPENROUTER_APP_NAME` (optional):
  - Used for OpenRouter recommended headers if set.

### Dependencies

- Remove `anthropic` dependency from `requirements.txt`.
- Add `requests` dependency (or use stdlib `urllib` if we choose to avoid adding deps).

## License

- Add `LICENSE` with **MIT License** (copyright Vishnu).

## Acceptance Criteria

1. App runs with no API keys configured: dashboard works; assistant works in guided mode; no crashes.
2. If `OPENROUTER_API_KEY` is configured: assistant uses OpenRouter LLM mode and returns query + results.
3. No remaining references to “Steve Lopez”, “BigZeeke”, or “TrakMotive” in UI and docs.
4. Repo contains a `LICENSE` file.

## Risks / Mitigations

- Free OpenRouter routing may be rate-limited: hybrid mode preserves functionality via guided mode.
- LLM may generate unsafe SQL: strict validation + SELECT-only constraints reduce risk.

