# Ink & Signal

A modern Flask blog platform with:

- Separate welcome homepage (`/`)
- Dedicated blog feed (`/blogs`)
- Email-based authentication (register/login)
- Author-only create/edit/delete permissions
- Markdown-enabled writing and reading experience
- PostgreSQL backend (works with Supabase Postgres URL)

## Tech Stack

- Python + Flask
- PostgreSQL via `psycopg`
- Jinja templates + custom CSS + vanilla JavaScript

## Project Structure

- `run.py`: app entrypoint
- `app/__init__.py`: Flask app factory and app config
- `app/routes.py`: routes, auth, post CRUD, sitemap/robots
- `app/db.py`: DB connection and table/index initialization
- `app/templates/`: HTML templates
- `app/static/style.css`: site styling
- `.env.example`: environment variable template

## Setup

1. Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

2. Install dependencies:

```powershell
pip install -r requirements.txt
```

3. Create `.env` (from `.env.example`) and set:

```env
SECRET_KEY=replace-with-random-secret
POSTGRES_URL=postgres://user:password@host:6543/postgres?sslmode=require
```

4. Run:

```powershell
python run.py
```

App runs at `http://127.0.0.1:5000`.

## Main Routes

- `/` - landing homepage
- `/blogs` - blog feed
- `/posts/<post_id>` - article detail
- `/create` - create article (login required)
- `/posts/<post_id>/edit` - edit article (owner only)
- `/posts/<post_id>/delete` - delete article (owner only)
- `/about`, `/contact`, `/sitemap.xml`, `/robots.txt`

## Security Notes

- Do not commit `.env` or `local_config.py`
- Rotate any database/API credentials that were ever exposed
- Use strong `SECRET_KEY` in production

## Deployment

You can deploy on Vercel with the existing `vercel.json` and `api/index.py`.
Set environment variables in deployment settings (`POSTGRES_URL`, `SECRET_KEY`).

