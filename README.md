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
| `GROKBOT_API_KEY` | Optional bearer token for the Grokbot integration |
| `GROKBOT_USERNAME` | Existing Sorot account whose projects Grokbot can access |

### Grokbot API

Generate a secret token and add it, plus the Sorot account to authorize, to the
repository-root `.env` file:

```bash
python -c 'import secrets; print(secrets.token_urlsafe(32))'
```

```dotenv
GROKBOT_API_KEY=paste-the-generated-token-here
GROKBOT_USERNAME=your-sorot-username
```

Restart the backend after changing `.env`. Send the key as
`Authorization: Bearer <GROKBOT_API_KEY>`. The versioned API is limited to the
configured account:

- `GET /api/grokbot/v1/projects` lists its projects.
- `GET /api/grokbot/v1/projects/{project_id}/papers` returns each paper's extracted
  full text, notes, and screening details.
- `POST /api/grokbot/v1/projects/{project_id}/papers` accepts a multipart `file`
  PDF and adds it through the regular extraction and screening pipeline.

The API key is a bearer secret: anyone who obtains it can use these endpoints.
Use HTTPS when the backend is reachable outside your machine, keep the key out
of source control and chat, and rotate it by replacing the value in `.env`.
Reading the library sends its extracted paper text to the Grokbot caller.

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

### One-time server setup

On the Ubuntu host (same style as the other project; deploy user has **no sudo**):

```bash
# as root once
sudo bash deploy/bootstrap_ubuntu.sh

# as deploy user
cp /path/to/app/.env.example /path/to/app/.env
nano /path/to/app/.env   # SESSION_SECRET, DB_*, DEEPSEEK_API_KEY, SEED_*
# after first rsync/sync of code + uv sync:
pm2 start /path/to/app/deploy/pm2/ecosystem.config.js
pm2 save
```

Point Cloudflare DNS for `example.com` at the server (proxied OK). Nginx listens on :80 and proxies to uvicorn on `127.0.0.1:8000`.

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
