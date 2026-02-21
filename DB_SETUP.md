# PostgreSQL Setup (Supabase DB URL)

Use the direct database connection string:

- `POSTGRES_URL=postgres://...`

You can set it in either:

- `.env`
- `local_config.py` (`POSTGRES_URL = "postgres://..."`)

## Local run

```bash
pip install -r requirements.txt
python run.py
```

## Notes

- Guests can read posts. 
- Creating/editing/deleting requires login.
- Login/Register uses the `users` table created automatically on startup.
- `posts` and `users` tables are auto-created if missing.
