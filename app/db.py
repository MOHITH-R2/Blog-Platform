import sqlite3
from .config import DATABASE_PATH
from werkzeug.security import generate_password_hash

def _get_db_path() -> str:
    if not DATABASE_PATH:
        raise RuntimeError("DATABASE_PATH is not configured.")
    return DATABASE_PATH

def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_get_db_path(), check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn

async def get_db():
    conn = _connect()
    try:
        yield conn
    finally:
        conn.close()

def _has_column(db: sqlite3.Connection, table: str, column: str) -> bool:
    rows = db.execute(f"PRAGMA table_info({table})").fetchall()
    return any(row["name"] == column for row in rows)

def _table_exists(db: sqlite3.Connection, table: str) -> bool:
    row = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None

def _columns(db: sqlite3.Connection, table: str) -> set[str]:
    rows = db.execute(f"PRAGMA table_info({table})").fetchall()
    return {row["name"] for row in rows}

def _ensure_column(db: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    if not _has_column(db, table, column):
        db.execute(f"ALTER TABLE {table} ADD COLUMN {definition}")

def _create_posts_table(db: sqlite3.Connection) -> None:
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            subtitle TEXT NOT NULL DEFAULT '',
            content TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'General',
            cover_image TEXT NOT NULL DEFAULT '',
            views INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP
        )
        """
    )

def _ensure_legacy_author(db: sqlite3.Connection) -> int:
    email = "legacy@inkandsignal.local"
    db.execute(
        """
        INSERT OR IGNORE INTO users (name, email, password_hash)
        VALUES (?, ?, ?)
        """,
        (email, email, "legacy-import"),
    )
    return db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()["id"]

def _sql_value(cols: set[str], column: str, fallback: str) -> str:
    return column if column in cols else fallback

def _migrate_legacy_posts(db: sqlite3.Connection) -> None:
    if not _table_exists(db, "posts"):
        return

    cols = _columns(db, "posts")
    if {"user_id", "content"}.issubset(cols):
        return

    has_legacy_rows = db.execute("SELECT 1 FROM posts LIMIT 1").fetchone() is not None
    db.execute("ALTER TABLE posts RENAME TO posts_legacy_import")
    _create_posts_table(db)
    if not has_legacy_rows:
        db.execute("DROP TABLE posts_legacy_import")
        return

    legacy_user_id = _ensure_legacy_author(db)
    legacy_cols = _columns(db, "posts_legacy_import")
    title_expr = _sql_value(legacy_cols, "title", "'Untitled'")
    body_expr = _sql_value(legacy_cols, "body", _sql_value(legacy_cols, "content", "''"))
    subtitle_expr = _sql_value(legacy_cols, "subtitle", "''")
    category_expr = _sql_value(legacy_cols, "category", "'General'")
    cover_expr = _sql_value(legacy_cols, "cover_image", "''")
    views_expr = _sql_value(legacy_cols, "views", "0")
    created_expr = _sql_value(legacy_cols, "created_at", "CURRENT_TIMESTAMP")
    updated_expr = _sql_value(legacy_cols, "updated_at", "NULL")

    db.execute(
        f"""
        INSERT INTO posts (id, user_id, title, subtitle, content, category, cover_image, views, created_at, updated_at)
        SELECT
            id,
            ?,
            COALESCE({title_expr}, 'Untitled'),
            COALESCE({subtitle_expr}, ''),
            COALESCE({body_expr}, ''),
            COALESCE({category_expr}, 'General'),
            COALESCE({cover_expr}, ''),
            COALESCE({views_expr}, 0),
            COALESCE({created_expr}, CURRENT_TIMESTAMP),
            {updated_expr}
        FROM posts_legacy_import
        """,
        (legacy_user_id,),
    )

def init_db() -> None:
    if not DATABASE_PATH:
        return
    
    db = _connect()
    try:
        with db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    email TEXT UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            _create_posts_table(db)
            _migrate_legacy_posts(db)
            _ensure_column(db, "posts", "subtitle", "subtitle TEXT NOT NULL DEFAULT ''")
            _ensure_column(db, "posts", "category", "category TEXT NOT NULL DEFAULT 'General'")
            _ensure_column(db, "posts", "cover_image", "cover_image TEXT NOT NULL DEFAULT ''")
            _ensure_column(db, "posts", "views", "views INTEGER NOT NULL DEFAULT 0")
            _ensure_column(db, "posts", "updated_at", "updated_at TIMESTAMP")
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS comments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                    author_name TEXT NOT NULL,
                    body TEXT NOT NULL,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            db.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_posts_created_at
                ON posts (created_at DESC)
                """
            )
            db.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_posts_category
                ON posts (category)
                """
            )
            db.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_comments_post_id
                ON comments (post_id, created_at DESC)
                """
            )
            # Insert demo content if database is empty
            cur = db.execute("SELECT COUNT(*) AS total FROM posts")
            total_posts = cur.fetchone()["total"]
            if total_posts == 0:
                demo_email = "demo@local"
                demo_password = "DemoPass123!"
                db.execute(
                    "INSERT OR IGNORE INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                    (demo_email, demo_email, generate_password_hash(demo_password)),
                )
                user_id = db.execute("SELECT id FROM users WHERE email = ?", (demo_email,)).fetchone()["id"]

                sample_posts = [
                    {
                        "title": "Quiet Writing: A Practice in Attention",
                        "subtitle": "Practices and prompts for slowing down and noticing.",
                        "category": "Essay",
                        "body": '''Quiet writing is the practice of paying attention to small things that often go unnoticed.

It is not noise; it is observation turned into language.

Quiet writing values restraint over flourish, precision over cleverness.

It asks the writer to slow down and collect the particulars of an ordinary moment.

The habit begins with noticing: the way light sits on a table, the scrape of a chair, the rhythm of a street.

A quiet paragraph can hold more meaning than a grandiose flourish because it trusts the reader's attention.

This practice is as much about listening as it is about speaking.

Writers who practice quiet work from a field of curiosity rather than from ambition.

They record without the immediate need to judge, classify, or perform.

Each sentence becomes a small excavation of thought.

Silence can be the scaffolding for clarity.

To write quietly, set a small, time-limited ritual: ten minutes of observation without crafting a thesis.

Let nerves settle and let the pen follow the eye.

Notice concrete details rather than abstractions; prefer the exact noun to the drift of metaphor.

Quiet writing trains you to see what you thought you already knew.

The discipline of returning to the ordinary builds an archive of sensory material.

When you assemble these materials, the larger essay often emerges of its own accord.

A quiet writer learns to edit ruthlessly: remove the line that tries too hard.

Simplicity in voice does not mean scarcity of thought.

Instead, it opens room for the reader to enter and complete the meaning.

Practice rewriting a single sentence until every word feels necessary.

Read your lines aloud and listen for moments of clutter.

Quietness on the page invites reconsideration and revision.

Over time, small observations aggregate into sustained argument or narrative.

Quiet writing is also a form of care — for language, for the world, for the reader.

It resists the urge to fill space with performance.

Instead it offers work that asks to be attended to.

Create boundaries: a small notebook, a daily walk, a fixed hour of solitude.

Honor these boundaries and keep the habit gentle so it can last.

Invite constraints: write only with a pen, or for a single page.

Constraints make the practice portable and durable.

Remember that quiet writing is not a refusal of seriousness; it is a method.

Method makes the work sustainable across years.

If you cultivate attention, the essays will grow from a deep source rather than from noise.

Return to the first paragraphs after a month and notice what remains.

The best quiet pieces appear inevitable, as if they had to be written that way.

Patience is part of the craft: allowance for slow accumulation rather than instant insight.

Sustained attention will teach you more than any quick exercise.
''',
                    },
                    {
                        "title": "Designing for the Everyday",
                        "subtitle": "How small design choices shape ordinary life.",
                        "category": "Design",
                        "body": '''Design for the everyday asks a simple question: how can ordinary objects make daily life a little better?

Good design begins with empathy for routines and constraints.

It studies what people already do and looks for small, unobtrusive ways to reduce friction.

Design is not only aesthetics; it is the choreography of interactions.

When an object works well, it feels inevitable and almost invisible.

Designers who focus on the everyday resist novelty for novelty's sake.

They value durability, repairability, and clarity of purpose.

Observing how people actually use a product reveals opportunities that laboratory testing misses.

Simple affordances, clear signifiers, and forgiving defaults create better experiences.

The best everyday designs scale quietly: they become habits rather than projects.

Consider the teapot that pours without dribbling or the app that returns you to where you left off.

These small kindnesses accumulate into a more livable day.

Designers should test with real people in real contexts, not only with prototypes in a lab.

Pay attention to accessibility and to edge cases — they often reveal broader improvements.

Designing for the everyday means designing for diverse bodies, schedules, and environments.

It requires patience and a willingness to iterate slowly.

When you measure success, look for reduced friction and increased calm, not applause.

Design that honors the everyday is sometimes invisible until it is absent.

When something is gone, you notice how much work it was doing for you.

So take the long view: small, consistent improvements beat sporadic brilliance.

Make space for repair, adaptation, and learning in your designs.

Finally, remember that design is a conversation with users — listen more than you lecture.
''',
                    },
                    {
                        "title": "Remote Work, Real Life",
                        "subtitle": "Practical habits for sustainable remote work.",
                        "category": "Culture",
                        "body": '''Remote work is less a location than a set of habits and boundaries.

It offers flexibility but asks for clear rhythms to prevent drift.

Start by defining a reliable morning routine that signals the start of the workday.

Set a dedicated workspace that signals focus and makes tools reachable.

Boundaries matter: use calendar blocks and clear status updates so colleagues know when you are available.

Communicate asynchronously whenever possible to reduce meeting overhead.

Over-communicate on decisions and expectations; written records are the archive of distributed teams.

Protect deep work time by scheduling uninterrupted hours for concentrating.

Use a timer or ritual to close work each day and transition into personal time.

Remote work requires attention to mental state: mix movement, social contact, and restorative rest.

Build micro-breaks into the day: short walks, stretching, or a cup of tea away from the screen.

Create rituals for collaboration: weekly check-ins, shared notes, and clear agendas.

Tools matter but only after you agree on norms for their use.

Make space for informal interaction so teams maintain trust and context.

Trust is built by predictable delivery and candid feedback, not by constant presence.

Consider time zone differences respectfully; avoid scheduling at the edges of people's days.

Design a meeting culture that starts and ends on time and honors participation.

Encourage people to share how they work and what they need to be effective.

Finally, remember that remote work is a human arrangement — care for people first.
''',
                    },
                    {
                        "title": "Small Habits, Big Changes",
                        "subtitle": "A gentle guide to habit formation.",
                        "category": "Personal",
                        "body": '''Big changes rarely arrive in single grand gestures; they arrive through persistent small acts.

Habits compound: a tiny action repeated daily becomes a foundation for larger work.

Start with an identity-based approach: decide who you want to be, then ask what a person like that would do.

Make the habit small enough that it is hard to refuse.

Attachment of new actions to existing routines helps them stick.

Reward the habit in small ways so your brain builds positive association.

Track progress privately; the visual cue of a streak can be motivating.

Be forgiving: when you miss a day, return quickly and avoid moralization.

Design your environment to nudge the behavior: make the desired action easier and the undesired one harder.

Over time, iterate the habit by increasing its scope slightly when it feels comfortable.

Avoid all-or-nothing thinking; consistency beats intensity.

Use accountability sparingly but meaningfully — a friend or a small group can help.

When changing habits, focus on one or two to maintain attention.

Replace identity confusion with clear, repeatable actions.

Remember that habit formation is an experiment: measure, adjust, repeat.

Small wins accumulate into durable change.
''',
                    },
                    {
                        "title": "Mindful Coding: Approaches and Rituals",
                        "subtitle": "How to code with intention and clarity.",
                        "category": "Tech",
                        "body": '''Mindful coding is about bringing attention and craft to everyday programming work.

It begins with slowing down enough to read code intentionally rather than skimming.

Start each session by clarifying a single goal and the smallest step you can take toward it.

Invest in good tests and simple abstractions: they are the grammar of long-lived systems.

When you feel stuck, step away and sketch the problem by hand before adding more lines of code.

Cultivate calm by keeping commits small and descriptive.

Practice clean error handling: helpful messages save future time and frustration.

Name things clearly; good names are tiny documentation.

Refactor when the code feels awkward, but keep the change small and reversible.

Use linting and formatting as background hygiene so your attention stays on behavior.

Take micro-breaks to prevent fatigue and to return with fresh perspective.

Discuss designs with colleagues early; a short conversation can prevent long rewrites.

Write code as if the next person to read it is a stressed version of yourself.

Mindful coding is also about caring for the cognitive load of future maintainers.

Finally, celebrate small progress and keep curiosity at the center of learning.
''',
                    },
                    {
                        "title": "Learning to Learn: A Personal Guide",
                        "subtitle": "Practical strategies for lifelong learning.",
                        "category": "Education",
                        "body": '''Learning to learn means discovering study processes that fit how you think and live.

Begin by setting clear, testable goals that point to what 'learned' actually looks like.

Practice retrieval: test yourself frequently rather than re-reading materials.

Space your practice: distributed sessions beat cramming for durable memory.

Mix topics when possible; interleaving strengthens discrimination and transfer.

Use examples and analogies to anchor abstract concepts to concrete experience.

Teach what you learn to a friend or an imaginary audience; explanation reveals gaps.

Embrace mistakes: errors are informative signals about what needs attention.

Create a habit of short, regular study sessions that fit your life.

Reflect on what methods worked and iterate your approach.

Maintain curiosity by connecting learning to meaningful projects.

Finally, be patient: skill growth is uneven but accumulates with steady attention.
''',
                    },
                ]

                for post in sample_posts:
                    db.execute(
                        "INSERT INTO posts (user_id, title, subtitle, content, category, cover_image, views) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (user_id, post["title"], post["subtitle"], post["body"], post["category"], post.get("cover_image", ""), 0),
                    )
    finally:
        db.close()
