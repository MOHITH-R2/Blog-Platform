# Ink & Signal

Ink & Signal is a polished multi-author blog built with FastAPI, SQLite, Jinja templates, and custom CSS. It includes a public homepage, searchable article feed, account-based publishing, author dashboards, comments, and basic SEO routes.

## Tech Stack

- Python + FastAPI
- SQLite
- Jinja templates
- Vanilla JavaScript
- Custom CSS

## Project Structure

- `run.py`: local app entrypoint
- `api/index.py`: Vercel serverless entrypoint
- `app/__init__.py`: FastAPI app factory, middleware, routes, error handlers
- `app/routes.py`: page routes, auth, post CRUD, comments, sitemap, robots
- `app/db.py`: SQLite connection, schema creation, legacy migration
- `app/templates/`: HTML templates
- `app/static/style.css`: site styling
- `test_home.py`, `test_render.py`: smoke and template tests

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

3. Create `.env` from `.env.example` and set a strong secret:

```env
SECRET_KEY=replace-with-random-secret
DATABASE_PATH=blog.db
HOST=127.0.0.1
PORT=5000
OPEN_BROWSER=0
```

4. Run locally:

```powershell
python run.py
```

The app runs at `http://127.0.0.1:5000`.

## Tests

Run the built-in smoke tests:

```powershell
python -m unittest
```

The tests use an ignored local `test_blog.db` file and remove it when complete.

## Main Routes

- `/`: homepage
- `/blogs`: searchable article feed
- `/posts/{post_id}`: article detail
- `/create`: create article, login required
- `/posts/{post_id}/edit`: edit article, owner only
- `/dashboard`: writer dashboard, login required
- `/about`, `/contact`, `/sitemap.xml`, `/robots.txt`

## Deployment

The existing `vercel.json` points all traffic to `api/index.py`. Set `SECRET_KEY` and `DATABASE_PATH` in the deployment environment. For persistent production data, use a durable database or mounted storage instead of ephemeral serverless filesystem storage.

## Security Notes

- Do not commit `.env` or `local_config.py`.
- Use a strong `SECRET_KEY` outside local development.
- Auth redirects only accept local paths.
