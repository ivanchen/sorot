# Sorot: Paper Audit

Read research papers fast **without trusting the AI blindly**. Built for the
*Literature Review* milestone: find 20+ papers, organize and describe them, and
explain how your own work differs and fills the gaps.

How it works:

1. **Upload a PDF.** The text is extracted page by page (PyMuPDF).
2. **Claude writes notes** in five columns (Problem, Method, Finding, Limitations, So what).
   Every factual note must come with an *exact quote* from the paper.
3. **A program, not the AI, checks every quote** against the paper text:
   - `verified`: found exactly (highlighted in the paper view)
   - `verified_loose`: found when punctuation and spacing are ignored
   - `not_found`: the quote doesn't exist, so the note is probably fabricated
   - Numbers in a note that are missing from its quote are flagged.
4. **You audit** each note: Correct, Wrong, or Unsure (about 5 minutes per paper).
5. **Export** only the notes you marked Correct: a literature review matrix
   (Markdown or CSV, one row per paper) plus per-paper notes with page numbers.

The "So what" note is drafted from your project description, so each paper ends with
a sentence about how it relates to your work and what gap remains. Edit it before marking it.

## Setup

Requirements: Python 3.13+, [uv](https://docs.astral.sh/uv/), MySQL 8+.

```bash
uv sync
cp .env.example .env        # then edit .env
```

`.env` keys:

| Key | Meaning |
|---|---|
| `DATABASE_URL` | `mysql+pymysql://USER:PASSWORD@localhost:3306/paper_audit` |
| `SESSION_SECRET` | Long random string used to sign login cookies |
| `SEED_USERNAME` / `SEED_PASSWORD` | Login account created by the seed command |
| `ANTHROPIC_API_KEY` | Claude API key (from console.anthropic.com) |
| `ANTHROPIC_MODEL` | Defaults to `claude-opus-5-5` |

### Database

Create the database and the MySQL user named in `DATABASE_URL` (asks for your MySQL root password):

```bash
./scripts/setup_mysql.sh
```

Then create the tables with Alembic and the login account:

```bash
uv run alembic upgrade head
uv run python -m paper_audit.seed
```

After you change `paper_audit/models.py`, create a migration with
`uv run alembic revision --autogenerate -m "describe change"` and review it before running `upgrade head`.

### Run

```bash
uv run uvicorn paper_audit.main:app --port 8000 --reload
```

Open http://localhost:8000 and sign in. Without an API key you can still click
**Add sample paper** to try the audit flow on a built-in demo paper.

## Tests

```bash
uv run pytest
```

Tests use in-memory SQLite and a fake Claude response, so they need neither MySQL nor an API key.

## Notes

- Each upload makes one Claude request with the full paper text. A typical 10-15 page paper
  costs a few cents and takes about a minute.
- Requests opt into server-side refusal fallbacks (`fallbacks: "default"`), so a rare
  safety decline on the main model is retried on a fallback model instead of failing.
- Scanned PDFs without a text layer are rejected; run OCR first.

## Project layout

```
paper_audit/
  main.py        FastAPI routes (JSON API under /api, frontend at /)
  models.py      SQLAlchemy models: users, papers, paragraphs, claims
  auth.py        scrypt password hashing, login session
  pdf.py         PDF to cleaned paragraphs with page numbers
  textclean.py   text normalization shared by ingestion and verification
  verify.py      quote location and number checks (no AI)
  extract.py     Claude structured-output call
  export.py      Markdown/CSV literature review export
  sample.py      built-in demo paper
  static/        login page and single-page frontend (plain JS)
alembic/         database migrations
tests/
```
