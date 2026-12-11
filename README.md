# Sorot: Paper Audit

Read research papers fast **without trusting the AI blindly**. Built for the
*Literature Review* milestone: find 20+ papers, organize and describe them, and
explain how your own work differs and fills the gaps.

How it works:

1. **Upload a PDF.** The text is extracted page by page (PyMuPDF).
2. **DeepSeek writes notes** in five columns (Problem, Method, Finding, Limitations, So what).
   Every factual note must come with an *exact quote* from the paper.
3. **A program, not the AI, checks every quote** against the paper text:
   - `verified`: found exactly (highlighted in the paper view)
   - `verified_loose`: found when punctuation and spacing are ignored
   - `not_found`: the quote doesn't exist, so the note is probably fabricated
   - Numbers in a note that are missing from its quote are flagged.
   - Separately, a lightweight model pass labels whether the quote *supports* the note
     (`supported` / `partial` / `unsupported`); if the API key is missing or the call
     fails, support stays `unchecked` and the audit still works.
4. **You audit** each note: Correct, Wrong, or Unsure (about 5 minutes per paper).
   Or use the **Audit queue** across all papers (riskiest notes first, keyboard
   shortcuts). You can **propose low-risk bulk accept** (verified quote + support
   check says supported): you review the list and confirm before anything is saved;
   those verdicts are recorded as bulk-accepted and can be undone.
5. **Export** works before every paper is finished: human Correct notes export
   unmarked; bulk-accepted notes are tagged `[bulk-accepted]` (or excluded); optional
   `[unaudited]` inclusion. Nothing unreviewed passes as hand-verified.

The "So what" note is drafted from your project description, so each paper ends with
a sentence about how it relates to your work and what gap remains. Edit it before marking it.

## Setup

Requirements: Python 3.13+, [uv](https://docs.astral.sh/uv/), MySQL 8+.

```bash
cd backend
uv sync
cp ../.env.example ../.env        # then edit .env at the repo root
```

`.env` keys (repo root):

| Key | Meaning |
|---|---|
| `DB_CONNECTION` | Driver name; `mysql` maps to SQLAlchemy `mysql+pymysql` |
| `DB_HOST` / `DB_PORT` | MySQL host and port |
| `DB_DATABASE` | Database name |
| `DB_USERNAME` / `DB_PASSWORD` | MySQL credentials |
| `SESSION_SECRET` | Long random string used to sign login cookies |
| `SEED_USERNAME` / `SEED_PASSWORD` | Login account created by the seed command |
| `DEEPSEEK_API_KEY` | DeepSeek API key (from platform.deepseek.com) |
| `DEEPSEEK_MODEL` | Defaults to `deepseek-chat` |
| `DEEPSEEK_BASE_URL` | Defaults to `https://api.deepseek.com` |

### Grokbot API

Sign in to Sorot and open **Grokbot API** from the projects page. Generate a key
there; Sorot shows the full key only once. Rotating a key immediately revokes the
previous key. Apply database migrations first with `uv run alembic upgrade head`
from `backend/`. Send the key as `Authorization: Bearer <key>`. The versioned
API is limited to the signed-in account that created the key:

- `GET /api/grokbot/v1/projects` lists its projects.
- `GET /api/grokbot/v1/projects/{project_id}/papers` (optional `?fields=summary`)
  returns papers with relevance score, reason, basis, and rubric version; omit
  `fields` for full paragraphs + claims. `screening.relevance_history` retains
  prior rubric scores.
- `GET /api/grokbot/v1/projects/{project_id}/papers/{paper_id}` one full paper.
- `PATCH /api/grokbot/v1/projects/{project_id}/papers/{paper_id}/metadata`
  to correct the paper's `year` metadata. This only changes the year and records
  the edit in the project audit trail; it does not change screening decisions.
- `GET /api/grokbot/v1/projects/{project_id}/audit/progress` audit and relevance
  rescore progress.
- `POST /api/grokbot/v1/projects/{project_id}/papers` upload a candidate PDF
  (`multipart` field `file`).
- Claim audit (AI pending review only; never overwrites human/bulk verdicts):
  `PATCH .../papers/{paper_id}/claims/{claim_id}/ai-review`,
  `POST .../claims/ai-review/bulk`, `POST .../claims/ai-review/bulk/undo`.
- Screening suggestions (stored as `screening.ai_suggestion`, not `decision`):
  `PUT`/`DELETE .../papers/{paper_id}/screening-suggestion`,
  `POST .../screening-suggestion/bulk`, `POST .../screening-suggestion/bulk/undo`.
- Rankings for Literature review order and bibliography selection:
  `PUT .../rankings` with `review_rank`, `closeness_pct`, `closeness_rationale`,
  and (for signed-in users) `bib_selected`.
  The Grokbot rankings endpoint does not accept or modify `bib_selected`.
  Selection controls the Literature review preview and Markdown/CSV exports.
  `GET /api/projects/{project_id}/bibliography.bib` downloads selected papers as
  BibTeX `@misc` entries with author, title, and year.
- Completeness checklist (defaults; optional override in project settings):
  `GET .../completeness-checklist`.
- Missing claim suggestions (pending Accept; not counted until accepted):
  `POST .../papers/{paper_id}/claim-suggestions`,
  `POST .../claim-suggestions/undo` with `batch_id`.

Evidence quotes must be exact substrings of the cited paragraph or the API
returns 422. Bulk requests allow at most 200 items; the API rate-limits about
60 requests/minute per key and rejects request bodies larger than 5 MiB. Read
the generated schema at `/openapi.json` or browse the interactive `/docs`.

Example requests (set `SOROT_URL`, `GROKBOT_API_KEY`, and project/paper/claim IDs):

```bash
export SOROT_URL=https://example.com
export AUTH_HEADER="Authorization: Bearer ${GROKBOT_API_KEY}"

curl -H "$AUTH_HEADER" \
  "$SOROT_URL/api/grokbot/v1/projects/1/papers?fields=summary"

curl -X PATCH -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  "$SOROT_URL/api/grokbot/v1/projects/1/papers/2/metadata" \
  -d '{"year":"2021"}'

curl -X PATCH -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  "$SOROT_URL/api/grokbot/v1/projects/1/papers/2/claims/3/ai-review" \
  -d '{
    "verdict": "partly_correct",
    "confidence": "high",
    "confidence_reason": "The wording overstates the result.",
    "evidence": [{"paragraph": 2, "page": 3, "quote": "Exact text copied from the paragraph."}],
    "note": "The paper describes a preliminary result.",
    "suggested_fix": "The preliminary result suggests a possible improvement."
  }'

curl -X POST -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  "$SOROT_URL/api/grokbot/v1/projects/1/claims/ai-review/bulk" \
  -d '{"items":[{"paper_id":2,"claim_id":3,"verdict":"correct","confidence":"high","evidence":[{"paragraph":2,"page":3,"quote":"Exact text copied from the paragraph."}]}]}'

curl -X POST -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  "$SOROT_URL/api/grokbot/v1/projects/1/claims/ai-review/bulk/undo" \
  -d '{"batch_id":"gb_batch_id_from_response"}'

curl -X PUT -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  "$SOROT_URL/api/grokbot/v1/projects/1/papers/2/screening-suggestion" \
  -d '{"decision":"core","relevance":3,"confidence":"high","reason":"Directly studies the review question.","evidence":[{"paragraph":2,"page":3,"quote":"Exact text copied from the paragraph."}]}'

curl -X POST -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  "$SOROT_URL/api/grokbot/v1/projects/1/papers/2/claim-suggestions" \
  -d '{"items":[{"column":"Method","kind":"extract","text":"Recruitment used mailing lists.","evidence":[{"paragraph":2,"page":3,"quote":"Exact text copied from the paragraph."}],"reason":"Recruitment details are missing.","checklist_item":"participants (n, siapa, rekrutmen)","confidence":"medium"}]}'

curl -H "$AUTH_HEADER" \
  "$SOROT_URL/api/grokbot/v1/projects/1/audit/progress"
```

Select papers for the bibliography from the **Bibliography** dropdown in each
**Rank** row, then save rankings. The **Bibliography** step follows **Rank** and
summarizes the selection with a BibTeX download. Markdown, CSV, and BibTeX
exports include only selected, non-discarded papers.

For a suggestion response's `batch_id`, the undo endpoints are
`POST /api/grokbot/v1/projects/{project_id}/claims/ai-review/bulk/undo`,
`POST /api/grokbot/v1/projects/{project_id}/screening-suggestion/bulk/undo`,
and `POST /api/grokbot/v1/projects/{project_id}/claim-suggestions/undo`.
AI write routes only create or replace pending suggestions. They cannot change
final claim verdicts, claim text/quotes, or `screening.decision`; only a signed-in
human action can accept, reject, or edit a suggestion. The human audit log is
available as `GET /api/projects/{project_id}/audit-trail.csv`.

In the UI, Grokbot claim audits show as **AI-audited, pending review** and new
claim suggestions as **AI-suggested, pending review** until you Accept, Reject,
or Edit them in Audit. Screening AI suggestions show a badge with Accept /
Reject on the Audit screening table. After Audit, the **Rank** stage orders
papers for Literature review export.

The API key is a bearer secret: anyone who obtains it can use these endpoints.
Sorot stores only a hash of the key. Use HTTPS when the backend is reachable
outside your machine, keep the key private, and revoke or rotate it from the
Grokbot API settings page if it is exposed. Reading the library sends its
extracted paper text to the Grokbot caller.

### Database

Create the database and the MySQL user named by the `DB_*` vars (asks for your MySQL root password):

```bash
./backend/scripts/setup_mysql.sh
```

Then from `backend/`, create the tables with Alembic and the login account:

```bash
cd backend
uv run alembic upgrade head
uv run python -m app.seed
```

After you change `backend/app/models.py`, create a migration with
`uv run alembic revision --autogenerate -m "describe change"` (from `backend/`) and review it before running `upgrade head`.

### Run

**Development** (React hot reload + API):

```bash
cd backend && uv run uvicorn app.main:app --port 8000 --reload
```

In another terminal:

```bash
cd frontend && npm install && npm run dev
```

Open http://localhost:5173 (Vite proxies `/api` to the backend). If the API runs on another port, set `VITE_API_TARGET=http://127.0.0.1:8000 npm run dev`.

**Production-style** (single server):

```bash
cd frontend && npm install && npm run build
cd backend && uv run uvicorn app.main:app --port 8000 --reload
```

Open http://localhost:8000 and sign in. Without an API key you can still click
**Add sample paper** to try the audit flow on a built-in demo paper.

## Tests

```bash
cd backend
uv run pytest
```

Tests use in-memory SQLite and a fake DeepSeek response, so they need neither MySQL nor an API key.

## Deploy (example.com)

Push to `main` runs [.github/workflows/deploy.yml](.github/workflows/deploy.yml): pytest → build `frontend/dist` → rsync to the server → `uv sync` + `alembic upgrade head` → restart.

On startup, outdated relevance scores are queued in the background (three
concurrent papers, with retries for DeepSeek errors). To run or retry manually
from `backend/`, use `uv run rescore_relevance --all` or
`uv run rescore_relevance --project <id>`. The project page also has a
**Rescore relevance** button; progress is available at
`GET /api/projects/{project_id}/relevance/rescore-status`. Rescoring preserves
human screening decisions and notes and appends the previous score to
`screening.relevance_history`.

### One-time server setup

On the Ubuntu host (same style as the other project; deploy user has **no sudo**):

```bash
# as root once (values stay out of the repo; pass them at install time)
sudo DOMAIN=example.com APP_DIR=/path/to/app APP_USER=<deploy-user> APP_PORT=8000 \
  bash deploy/bootstrap_ubuntu.sh

# as deploy user
cp /path/to/app/.env.example /path/to/app/.env
nano /path/to/app/.env   # SESSION_SECRET, DB_*, DEEPSEEK_API_KEY, SEED_*, APP_PORT, DOMAIN
# after first rsync/sync of code + uv sync:
pm2 start /path/to/app/deploy/pm2/ecosystem.config.js
pm2 save
```

Point Cloudflare DNS for `example.com` at the server (proxied OK). Nginx listens on :80 and proxies to uvicorn on `127.0.0.1:$APP_PORT`, the same `APP_PORT` as in `.env`. PM2 reads `APP_PORT` from `.env` and fails to start if it is missing.

### GitHub secrets (Environment: `production`)

Reuse the other project’s SSH secrets; only path + restart differ:

| Secret | Example |
|---|---|
| `DEPLOY_HOST` | same as the other project |
| `DEPLOY_USER` | same as the other project (`<deploy-user>`) |
| `DEPLOY_SSH_KEY` | same as the other project |
| `DEPLOY_PATH` | `/path/to/app` |
| `DEPLOY_PORT` | `22` (optional) |
| `DEPLOY_RESTART_CMD` | `pm2 restart sorot` |

After the first successful deploy, create the login user once (as `<deploy-user>`):

```bash
cd /path/to/app/backend
uv run python -m app.seed
```

## Notes

- Each upload makes one DeepSeek request with the full paper text (JSON output mode, validated
  with Pydantic; one automatic retry if the JSON is malformed). A typical paper costs well under
  a cent and takes about a minute.
- DeepSeek's API is OpenAI-compatible, so the code uses the `openai` SDK with DeepSeek's base URL.
- Scanned PDFs without a text layer are rejected; run OCR first.

## Project layout

```
backend/
  app/   FastAPI package (JSON API under /api, serves frontend at /)
  alembic/       database migrations
  tests/
  scripts/
frontend/        Vite + React UI (`npm run dev` / `npm run build` → `dist/`)
.env             secrets (repo root)
```
