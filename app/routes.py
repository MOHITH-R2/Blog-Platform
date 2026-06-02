import math
import re
import time
from typing import Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .flash import flash
from .templating import render_template

router = APIRouter()

POSTS_PER_PAGE = 8
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
LOGIN_ATTEMPT_LIMIT = 5
LOGIN_LOCK_SECONDS = 120
DEFAULT_CATEGORY = "Essay"
SORT_OPTIONS = {"newest", "oldest", "popular", "discussed"}
DEFAULT_COVERS = [
    "https://images.unsplash.com/photo-1499750310107-5fef28a66643?auto=format&fit=crop&w=1200&q=80",
    "https://images.unsplash.com/photo-1516321318423-f06f85e504b3?auto=format&fit=crop&w=1200&q=80",
    "https://images.unsplash.com/photo-1497366754035-f200968a6e72?auto=format&fit=crop&w=1200&q=80",
    "https://images.unsplash.com/photo-1455390582262-044cdead277a?auto=format&fit=crop&w=1200&q=80",
]


def _as_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_next_url(request: Request, next_url: str = "", default_url: str = "/") -> str:
    next_url = (next_url or request.query_params.get("next", "")).strip()
    if next_url.startswith("/") and not next_url.startswith("//") and "\\" not in next_url:
        return next_url
    return default_url


def _auth_redirect(request: Request, mode: str = "login", next_url: str = "") -> RedirectResponse:
    next_path = _safe_next_url(request, next_url)
    params = {"login": "1", "auth": mode}
    if next_path and next_path != "/":
        params["next"] = next_path
    url = f"/?{urlencode(params)}"
    return RedirectResponse(url=url, status_code=303)


def _validate_email(email: str) -> tuple[bool, str]:
    if not email:
        return False, "Email is required."
    if not EMAIL_RE.fullmatch(email):
        return False, "Enter a valid email address."
    return True, ""


def _validate_password(password: str) -> tuple[bool, str]:
    if len(password) < 8:
        return False, "Password must be at least 8 characters."
    if not any(ch.islower() for ch in password):
        return False, "Password must include a lowercase letter."
    if not any(ch.isupper() for ch in password):
        return False, "Password must include an uppercase letter."
    if not any(ch.isdigit() for ch in password):
        return False, "Password must include a number."
    if not any(ch in "!@#$%^&*()-_=+[]{};:,.?/\\|" for ch in password):
        return False, "Password must include a special character."
    return True, ""


def _normalize_category(category: str) -> str:
    category = re.sub(r"\s+", " ", (category or "").strip())
    return category[:40] or DEFAULT_CATEGORY


def _validate_cover_url(cover_image: str) -> tuple[bool, str]:
    cover_image = (cover_image or "").strip()
    if not cover_image:
        return True, ""
    if cover_image.startswith(("http://", "https://")):
        return True, ""
    return False, "Cover image must be a full http:// or https:// URL."


def _read_minutes(body: str) -> int:
    words = len((body or "").split())
    return max(1, math.ceil(words / 220)) if words else 0


def _excerpt(body: str, limit: int = 260) -> str:
    text = re.sub(r"\s+", " ", (body or "").strip())
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _default_cover(post_id: int) -> str:
    return DEFAULT_COVERS[post_id % len(DEFAULT_COVERS)]


def _hydrate_post(row) -> dict:
    post = dict(row)
    post["body"] = post.get("body") or ""
    post["subtitle"] = post.get("subtitle") or ""
    post["category"] = post.get("category") or DEFAULT_CATEGORY
    post["views"] = _as_int(post.get("views"))
    post["comment_count"] = _as_int(post.get("comment_count"))
    post["read_minutes"] = _read_minutes(post["body"])
    post["excerpt"] = _excerpt(post["subtitle"] or post["body"])
    post["cover_image"] = post.get("cover_image") or _default_cover(_as_int(post.get("id")))
    return post


def _build_post_payload(title: str, subtitle: str, category: str, cover_image: str, body: str) -> dict:
    return {
        "title": (title or "").strip(),
        "subtitle": re.sub(r"\s+", " ", (subtitle or "").strip()),
        "category": _normalize_category(category),
        "cover_image": (cover_image or "").strip(),
        "body": (body or "").strip(),
    }


def _validate_post_payload(payload: dict) -> tuple[bool, str]:
    if not payload["title"] or not payload["body"]:
        return False, "Title and body are required."
    if len(payload["title"]) > 160:
        return False, "Title must be 160 characters or fewer."
    if len(payload["subtitle"]) > 220:
        return False, "Subtitle must be 220 characters or fewer."
    ok, message = _validate_cover_url(payload["cover_image"])
    if not ok:
        return False, message
    return True, ""


def _is_login_locked(request: Request) -> tuple[bool, int]:
    now = int(time.time())
    lock_until = int(request.session.get("auth_lock_until", 0))
    if lock_until > now:
        return True, lock_until - now
    return False, 0


def _record_login_failure(request: Request) -> None:
    fails = int(request.session.get("auth_failures", 0)) + 1
    request.session["auth_failures"] = fails
    if fails >= LOGIN_ATTEMPT_LIMIT:
        request.session["auth_lock_until"] = int(time.time()) + LOGIN_LOCK_SECONDS
        request.session["auth_failures"] = 0


def _clear_login_failures(request: Request) -> None:
    request.session.pop("auth_failures", None)
    request.session.pop("auth_lock_until", None)


def _fetch_post(db, post_id: str) -> dict | None:
    post_id_int = _as_int(post_id, -1)
    if post_id_int < 1:
        return None

    cur = db.execute(
        """
        SELECT
            p.id,
            p.title,
            p.subtitle,
            p.content AS body,
            p.category,
            p.cover_image,
            p.views,
            p.user_id,
            p.created_at,
            p.updated_at,
            u.name AS author,
            (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count
        FROM posts p
        LEFT JOIN users u ON u.id = p.user_id
        WHERE p.id = ?
        """,
        (post_id_int,),
    )
    row = cur.fetchone()
    return _hydrate_post(row) if row else None


def _fetch_comments(db, post_id: int) -> list[dict]:
    cur = db.execute(
        """
        SELECT c.id, c.post_id, c.user_id, c.author_name, c.body, c.created_at
        FROM comments c
        WHERE c.post_id = ?
        ORDER BY c.created_at DESC
        """,
        (post_id,),
    )
    return [dict(row) for row in cur.fetchall()]


def _fetch_category_options(db) -> list[dict]:
    cur = db.execute(
        """
        SELECT category, COUNT(*) AS total
        FROM posts
        WHERE COALESCE(category, '') <> ''
        GROUP BY category
        ORDER BY total DESC, category ASC
        LIMIT 12
        """
    )
    return [dict(row) for row in cur.fetchall()]


def require_login(request: Request):
    user = request.session.get("user")
    if not user:
        flash(request, "Please log in to write or manage posts.")
        return None
    return user


@router.get("/", response_class=HTMLResponse, name="home")
async def home(request: Request, db=Depends(get_db)):
    stats = {"posts": 0, "writers": 0, "comments": 0, "views": 0}
    featured_posts = []
    recent_posts = []
    categories = []

    try:
        stats["posts"] = db.execute("SELECT COUNT(*) AS total FROM posts").fetchone()["total"]
        stats["writers"] = db.execute("SELECT COUNT(*) AS total FROM users").fetchone()["total"]
        stats["comments"] = db.execute("SELECT COUNT(*) AS total FROM comments").fetchone()["total"]
        stats["views"] = db.execute("SELECT COALESCE(SUM(views), 0) AS total FROM posts").fetchone()["total"]

        cur = db.execute(
            """
            SELECT
                p.id, p.title, p.subtitle, p.content AS body, p.category, p.cover_image,
                p.views, p.user_id, p.created_at, p.updated_at, u.name AS author,
                (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count
            FROM posts p
            LEFT JOIN users u ON u.id = p.user_id
            ORDER BY p.views DESC, p.created_at DESC
            LIMIT 3
            """
        )
        featured_posts = [_hydrate_post(row) for row in cur.fetchall()]

        cur = db.execute(
            """
            SELECT
                p.id, p.title, p.subtitle, p.content AS body, p.category, p.cover_image,
                p.views, p.user_id, p.created_at, p.updated_at, u.name AS author,
                (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count
            FROM posts p
            LEFT JOIN users u ON u.id = p.user_id
            ORDER BY p.created_at DESC
            LIMIT 5
            """
        )
        recent_posts = [_hydrate_post(row) for row in cur.fetchall()]
        categories = _fetch_category_options(db)
    except Exception:
        flash(request, "Unable to load the publication dashboard.")

    return render_template(
        request,
        "home.html",
        stats=stats,
        featured_posts=featured_posts,
        recent_posts=recent_posts,
        categories=categories,
    )


@router.get("/blogs", response_class=HTMLResponse, name="index")
async def index(
    request: Request,
    page: int = Query(1, ge=1),
    q: str = Query("", max_length=120),
    category: str = Query("", max_length=40),
    sort: str = Query("newest", max_length=16),
    db=Depends(get_db),
):
    q = (q or "").strip()
    category = (category or "").strip()
    sort = sort if sort in SORT_OPTIONS else "newest"
    offset = (page - 1) * POSTS_PER_PAGE
    where_parts = []
    params = []

    if q:
        like = f"%{q}%"
        where_parts.append("(p.title LIKE ? OR p.subtitle LIKE ? OR p.content LIKE ? OR u.name LIKE ?)")
        params.extend([like, like, like, like])
    if category:
        where_parts.append("LOWER(p.category) = LOWER(?)")
        params.append(category)

    where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
    order_sql = {
        "newest": "p.created_at DESC",
        "oldest": "p.created_at ASC",
        "popular": "p.views DESC, p.created_at DESC",
        "discussed": "comment_count DESC, p.created_at DESC",
    }[sort]

    total_posts = 0
    posts = []
    categories = []

    try:
        cur = db.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM posts p
            LEFT JOIN users u ON u.id = p.user_id
            {where_sql}
            """,
            params,
        )
        total_posts = cur.fetchone()["total"]

        cur = db.execute(
            f"""
            SELECT
                p.id, p.title, p.subtitle, p.content AS body, p.category, p.cover_image,
                p.views, p.user_id, p.created_at, p.updated_at, u.name AS author,
                (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count
            FROM posts p
            LEFT JOIN users u ON u.id = p.user_id
            {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
            """,
            [*params, POSTS_PER_PAGE, offset],
        )
        posts = [_hydrate_post(row) for row in cur.fetchall()]
        categories = _fetch_category_options(db)
    except Exception:
        flash(request, "Unable to load posts. Check database connection.")

    total_pages = (total_posts + POSTS_PER_PAGE - 1) // POSTS_PER_PAGE if total_posts else 1
    if page > total_pages and total_posts > 0:
        return RedirectResponse(
            url=f"/blogs?page={total_pages}&q={q}&category={category}&sort={sort}",
            status_code=303,
        )

    return render_template(
        request,
        "index.html",
        posts=posts,
        categories=categories,
        page=page,
        q=q,
        category=category,
        sort=sort,
        total_posts=total_posts,
        total_pages=total_pages,
        has_prev=page > 1,
        has_next=page < total_pages,
    )


@router.get("/dashboard", response_class=HTMLResponse, name="dashboard")
async def dashboard(request: Request, db=Depends(get_db)):
    user = require_login(request)
    if not user:
        return RedirectResponse(url="/?login=1&auth=login&next=/dashboard", status_code=303)

    stats = {"posts": 0, "views": 0, "comments": 0, "avg_read": 0}
    posts = []

    try:
        cur = db.execute(
            """
            SELECT
                p.id, p.title, p.subtitle, p.content AS body, p.category, p.cover_image,
                p.views, p.user_id, p.created_at, p.updated_at, u.name AS author,
                (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count
            FROM posts p
            LEFT JOIN users u ON u.id = p.user_id
            WHERE p.user_id = ?
            ORDER BY p.created_at DESC
            """,
            (user["id"],),
        )
        posts = [_hydrate_post(row) for row in cur.fetchall()]
        stats["posts"] = len(posts)
        stats["views"] = sum(post["views"] for post in posts)
        stats["comments"] = sum(post["comment_count"] for post in posts)
        stats["avg_read"] = round(sum(post["read_minutes"] for post in posts) / len(posts), 1) if posts else 0
    except Exception:
        flash(request, "Unable to load your dashboard.")

    return render_template(request, "dashboard.html", posts=posts, stats=stats)


@router.get("/about", response_class=HTMLResponse, name="about")
async def about(request: Request):
    return render_template(request, "about.html")


@router.get("/contact", response_class=HTMLResponse, name="contact")
async def contact(request: Request):
    return render_template(request, "contact.html")


@router.get("/robots.txt", name="robots")
async def robots(request: Request):
    base_url = str(request.base_url).rstrip("/")
    body = "\n".join(["User-agent: *", "Allow: /", f"Sitemap: {base_url}/sitemap.xml"])
    return Response(content=body, media_type="text/plain")


@router.get("/favicon.ico", name="favicon")
async def favicon():
    return RedirectResponse(url="/static/favicon.svg", status_code=303)


@router.get("/sitemap.xml", name="sitemap")
async def sitemap(request: Request, db=Depends(get_db)):
    base_url = str(request.base_url).rstrip("/")
    pages = [
        f"{base_url}/",
        f"{base_url}/blogs",
        f"{base_url}/dashboard",
        f"{base_url}/about",
        f"{base_url}/contact",
    ]
    try:
        cur = db.execute("SELECT id FROM posts ORDER BY created_at DESC LIMIT 500")
        for row in cur.fetchall():
            pages.append(f"{base_url}/posts/{row['id']}")
    except Exception:
        pass

    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for page in pages:
        lines.append(f"  <url><loc>{page}</loc></url>")
    lines.append("</urlset>")
    return Response(content="\n".join(lines), media_type="application/xml")


@router.get("/posts/{post_id}", response_class=HTMLResponse, name="post_detail")
async def post_detail(request: Request, post_id: str, db=Depends(get_db)):
    post_id_int = _as_int(post_id, -1)
    if post_id_int < 1:
        raise HTTPException(status_code=404)

    db.execute("UPDATE posts SET views = COALESCE(views, 0) + 1 WHERE id = ?", (post_id_int,))
    db.commit()

    post = _fetch_post(db, post_id)
    if post is None:
        raise HTTPException(status_code=404)
    comments = _fetch_comments(db, post["id"])
    return render_template(request, "detail.html", post=post, comments=comments)


@router.get("/create", response_class=HTMLResponse, name="create_post")
async def create_post_form(request: Request):
    user = require_login(request)
    if not user:
        return RedirectResponse(url="/?login=1&auth=login&next=/create", status_code=303)

    return render_template(
        request,
        "form.html",
        page_title="Create Post",
        submit_label="Publish",
        post={"title": "", "subtitle": "", "category": DEFAULT_CATEGORY, "cover_image": "", "body": ""},
    )


@router.post("/create", response_class=HTMLResponse)
async def create_post(
    request: Request,
    title: str = Form(""),
    subtitle: str = Form(""),
    category: str = Form(DEFAULT_CATEGORY),
    cover_image: str = Form(""),
    body: str = Form(""),
    db=Depends(get_db),
):
    user = require_login(request)
    if not user:
        return RedirectResponse(url="/?login=1&auth=login&next=/create", status_code=303)

    payload = _build_post_payload(title, subtitle, category, cover_image, body)
    ok, message = _validate_post_payload(payload)
    if not ok:
        flash(request, message)
        return render_template(request, "form.html", page_title="Create Post", submit_label="Publish", post=payload)

    try:
        db.execute(
            """
            INSERT INTO posts (title, subtitle, content, category, cover_image, user_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                payload["title"],
                payload["subtitle"],
                payload["body"],
                payload["category"],
                payload["cover_image"],
                user["id"],
            ),
        )
        db.commit()
        flash(request, "Post published.")
        return RedirectResponse(url="/dashboard", status_code=303)
    except Exception:
        db.rollback()
        flash(request, "Could not publish post.")
        return render_template(request, "form.html", page_title="Create Post", submit_label="Publish", post=payload)


@router.get("/posts/{post_id}/edit", response_class=HTMLResponse, name="edit_post_form")
async def edit_post_form(request: Request, post_id: str, db=Depends(get_db)):
    user = require_login(request)
    if not user:
        return RedirectResponse(url=f"/?login=1&auth=login&next=/posts/{post_id}/edit", status_code=303)

    post = _fetch_post(db, post_id)
    if post is None:
        raise HTTPException(status_code=404)

    if post.get("user_id") and str(post["user_id"]) != str(user["id"]):
        flash(request, "You can edit only your own posts.")
        return RedirectResponse(url=f"/posts/{post_id}", status_code=303)

    return render_template(request, "form.html", page_title="Edit Post", submit_label="Save Changes", post=post)


@router.post("/posts/{post_id}/edit", response_class=HTMLResponse)
async def edit_post(
    request: Request,
    post_id: str,
    title: str = Form(""),
    subtitle: str = Form(""),
    category: str = Form(DEFAULT_CATEGORY),
    cover_image: str = Form(""),
    body: str = Form(""),
    db=Depends(get_db),
):
    user = require_login(request)
    if not user:
        return RedirectResponse(url=f"/?login=1&auth=login&next=/posts/{post_id}/edit", status_code=303)

    post = _fetch_post(db, post_id)
    if post is None:
        raise HTTPException(status_code=404)

    if post.get("user_id") and int(post["user_id"]) != int(user["id"]):
        flash(request, "You can edit only your own posts.")
        return RedirectResponse(url=f"/posts/{post_id}", status_code=303)

    payload = _build_post_payload(title, subtitle, category, cover_image, body)
    payload["id"] = post_id
    ok, message = _validate_post_payload(payload)
    if not ok:
        flash(request, message)
        return render_template(request, "form.html", page_title="Edit Post", submit_label="Save Changes", post=payload)

    try:
        db.execute(
            """
            UPDATE posts
            SET title = ?, subtitle = ?, content = ?, category = ?, cover_image = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                payload["title"],
                payload["subtitle"],
                payload["body"],
                payload["category"],
                payload["cover_image"],
                int(post_id),
            ),
        )
        db.commit()
        flash(request, "Post updated.")
        return RedirectResponse(url=f"/posts/{post_id}", status_code=303)
    except Exception:
        db.rollback()
        flash(request, "Could not update post.")
        return render_template(request, "form.html", page_title="Edit Post", submit_label="Save Changes", post=payload)


@router.post("/posts/{post_id}/delete", name="delete_post")
async def delete_post(request: Request, post_id: str, db=Depends(get_db)):
    user = require_login(request)
    if not user:
        return RedirectResponse(url="/?login=1&auth=login", status_code=303)

    post = _fetch_post(db, post_id)
    if post is None:
        raise HTTPException(status_code=404)

    if post.get("user_id") and int(post["user_id"]) != int(user["id"]):
        flash(request, "You can delete only your own posts.")
        return RedirectResponse(url=f"/posts/{post_id}", status_code=303)

    try:
        db.execute("DELETE FROM comments WHERE post_id = ?", (int(post_id),))
        db.execute("DELETE FROM posts WHERE id = ?", (int(post_id),))
        db.commit()
        flash(request, "Post deleted.")
    except Exception:
        db.rollback()
        flash(request, "Could not delete post.")
    return RedirectResponse(url="/dashboard", status_code=303)


@router.post("/posts/{post_id}/comments", name="add_comment")
async def add_comment(request: Request, post_id: str, body: str = Form(""), db=Depends(get_db)):
    user = require_login(request)
    if not user:
        return RedirectResponse(url=f"/?login=1&auth=login&next=/posts/{post_id}", status_code=303)

    post = _fetch_post(db, post_id)
    if post is None:
        raise HTTPException(status_code=404)

    body = (body or "").strip()
    if not body:
        flash(request, "Comment cannot be empty.")
        return RedirectResponse(url=f"/posts/{post_id}#comments", status_code=303)
    if len(body) > 1000:
        flash(request, "Comment must be 1000 characters or fewer.")
        return RedirectResponse(url=f"/posts/{post_id}#comments", status_code=303)

    try:
        db.execute(
            """
            INSERT INTO comments (post_id, user_id, author_name, body)
            VALUES (?, ?, ?, ?)
            """,
            (post["id"], user["id"], user["email"], body),
        )
        db.commit()
        flash(request, "Comment added.")
    except Exception:
        db.rollback()
        flash(request, "Could not add comment.")
    return RedirectResponse(url=f"/posts/{post_id}#comments", status_code=303)


@router.post("/comments/{comment_id}/delete", name="delete_comment")
async def delete_comment(request: Request, comment_id: str, db=Depends(get_db)):
    user = require_login(request)
    if not user:
        return RedirectResponse(url="/?login=1&auth=login", status_code=303)

    cur = db.execute(
        """
        SELECT c.id, c.post_id, c.user_id, p.user_id AS post_owner_id
        FROM comments c
        JOIN posts p ON p.id = c.post_id
        WHERE c.id = ?
        """,
        (_as_int(comment_id, -1),),
    )
    comment = cur.fetchone()
    if not comment:
        raise HTTPException(status_code=404)

    can_delete = str(comment["user_id"]) == str(user["id"]) or str(comment["post_owner_id"]) == str(user["id"])
    if not can_delete:
        flash(request, "You can delete only comments on your posts or your own comments.")
        return RedirectResponse(url=f"/posts/{comment['post_id']}#comments", status_code=303)

    try:
        db.execute("DELETE FROM comments WHERE id = ?", (comment["id"],))
        db.commit()
        flash(request, "Comment deleted.")
    except Exception:
        db.rollback()
        flash(request, "Could not delete comment.")
    return RedirectResponse(url=f"/posts/{comment['post_id']}#comments", status_code=303)


@router.post("/auth/register", name="register")
async def register(
    request: Request,
    email: str = Form(""),
    password: str = Form(""),
    confirm_password: str = Form(""),
    next_url: str = Form("", alias="next"),
    db=Depends(get_db),
):
    email = email.strip().lower()
    password = password.strip()
    confirm_password = confirm_password.strip()
    safe_next_url = _safe_next_url(request, next_url)

    ok, message = _validate_email(email)
    if not ok:
        flash(request, message)
        return _auth_redirect(request, "register", next_url)

    ok, message = _validate_password(password)
    if not ok:
        flash(request, message)
        return _auth_redirect(request, "register", next_url)

    if password != confirm_password:
        flash(request, "Passwords do not match.")
        return _auth_redirect(request, "register", next_url)

    try:
        cur = db.execute("SELECT 1 FROM users WHERE LOWER(COALESCE(email, name)) = LOWER(?)", (email,))
        if cur.fetchone():
            flash(request, "An account with this email already exists.")
            return _auth_redirect(request, "register", next_url)

        db.execute(
            """
            INSERT INTO users (name, email, password_hash)
            VALUES (?, ?, ?)
            """,
            (email, email, generate_password_hash(password)),
        )
        db.commit()

        cur = db.execute("SELECT last_insert_rowid() AS id")
        user_id = cur.fetchone()["id"]
    except Exception:
        db.rollback()
        flash(request, "Could not create account right now. Please try again.")
        return _auth_redirect(request, "register", next_url)

    request.session["user"] = {"id": user_id, "email": email}
    flash(request, "Account created and logged in.")
    return RedirectResponse(url=safe_next_url, status_code=303)


@router.post("/auth/login", name="login")
async def login(
    request: Request,
    email: str = Form(""),
    password: str = Form(""),
    remember_me: Optional[str] = Form(None),
    next_url: str = Form("", alias="next"),
    db=Depends(get_db),
):
    email = email.strip().lower()
    password = password.strip()
    remember = remember_me == "on"
    safe_next_url = _safe_next_url(request, next_url)

    locked, seconds_left = _is_login_locked(request)
    if locked:
        flash(request, f"Too many failed attempts. Try again in {seconds_left} seconds.")
        return _auth_redirect(request, "login", next_url)

    ok, message = _validate_email(email)
    if not ok:
        flash(request, message)
        return _auth_redirect(request, "login", next_url)

    if not password:
        flash(request, "Password is required.")
        return _auth_redirect(request, "login", next_url)

    try:
        cur = db.execute(
            """
            SELECT id, COALESCE(email, name) AS email, password_hash
            FROM users
            WHERE LOWER(COALESCE(email, name)) = LOWER(?)
            """,
            (email,),
        )
        user = cur.fetchone()
    except Exception:
        flash(request, "Login failed. Check database configuration.")
        return _auth_redirect(request, "login", next_url)

    if not user or not check_password_hash(user["password_hash"], password):
        _record_login_failure(request)
        flash(request, "Invalid email or password.")
        return _auth_redirect(request, "login", next_url)

    _clear_login_failures(request)
    if remember:
        pass
    request.session["user"] = {"id": user["id"], "email": user["email"]}
    flash(request, "Logged in.")
    return RedirectResponse(url=safe_next_url, status_code=303)


@router.post("/auth/logout", name="logout")
async def logout(request: Request):
    request.session.pop("user", None)
    flash(request, "Logged out.")
    return RedirectResponse(url="/", status_code=303)
