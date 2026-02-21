from functools import wraps
import re
import time
from uuid import UUID

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db

bp = Blueprint("blog", __name__)
POSTS_PER_PAGE = 8
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
LOGIN_ATTEMPT_LIMIT = 5
LOGIN_LOCK_SECONDS = 120


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user"):
            flash("Please log in to write or manage posts.")
            return redirect(url_for("blog.home", login=1, auth="login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def _safe_next_url(default_endpoint: str = "blog.home") -> str:
    next_url = request.form.get("next", "").strip() or request.args.get("next", "").strip()
    if next_url.startswith("/"):
        return next_url
    return url_for(default_endpoint)


def _safe_next_path(default_path: str = "/") -> str:
    next_path = request.form.get("next", "").strip() or request.args.get("next", "").strip()
    if next_path.startswith("/"):
        return next_path
    return default_path


def _auth_redirect(mode: str = "login") -> object:
    return redirect(url_for("blog.home", login=1, auth=mode, next=_safe_next_path()))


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


def _is_login_locked() -> tuple[bool, int]:
    now = int(time.time())
    lock_until = int(session.get("auth_lock_until", 0))
    if lock_until > now:
        return True, lock_until - now
    return False, 0


def _record_login_failure() -> None:
    fails = int(session.get("auth_failures", 0)) + 1
    session["auth_failures"] = fails
    if fails >= LOGIN_ATTEMPT_LIMIT:
        session["auth_lock_until"] = int(time.time()) + LOGIN_LOCK_SECONDS
        session["auth_failures"] = 0


def _clear_login_failures() -> None:
    session.pop("auth_failures", None)
    session.pop("auth_lock_until", None)


def _fetch_post(post_id: str) -> dict | None:
    try:
        uuid_value = str(UUID(post_id))
    except (ValueError, TypeError):
        return None

    db = get_db()
    with db.cursor() as cur:
        cur.execute(
            """
            SELECT p.id, p.title, p.content AS body, p.user_id, p.created_at, u.name AS author
            FROM posts p
            LEFT JOIN users u ON u.id = p.user_id
            WHERE p.id = %s::uuid
            """,
            (uuid_value,),
        )
        return cur.fetchone()


@bp.route("/")
def home():
    latest_posts: list[dict] = []
    try:
        db = get_db()
        with db.cursor() as cur:
            cur.execute(
                """
                SELECT p.id, p.title, p.content AS body, p.user_id, p.created_at, u.name AS author
                FROM posts p
                LEFT JOIN users u ON u.id = p.user_id
                ORDER BY p.created_at DESC
                LIMIT 6
                """
            )
            latest_posts = cur.fetchall()
    except Exception:
        latest_posts = []
    return render_template("home.html", latest_posts=latest_posts)


@bp.route("/blogs")
def index():
    page = request.args.get("page", default=1, type=int)
    if page < 1:
        page = 1
    offset = (page - 1) * POSTS_PER_PAGE

    try:
        db = get_db()
        with db.cursor() as cur:
            cur.execute("SELECT COUNT(*)::int AS total FROM posts")
            total_posts = cur.fetchone()["total"]
            cur.execute(
                """
                SELECT p.id, p.title, p.content AS body, p.user_id, p.created_at, u.name AS author
                FROM posts p
                LEFT JOIN users u ON u.id = p.user_id
                ORDER BY p.created_at DESC
                LIMIT %s OFFSET %s
                """
                ,
                (POSTS_PER_PAGE, offset),
            )
            posts = cur.fetchall()
    except Exception:
        total_posts = 0
        posts = []
        flash("Unable to load posts. Check POSTGRES_URL and database access.")

    total_pages = (total_posts + POSTS_PER_PAGE - 1) // POSTS_PER_PAGE if total_posts else 1
    if page > total_pages and total_posts > 0:
        return redirect(url_for("blog.index", page=total_pages))

    return render_template(
        "index.html",
        posts=posts,
        page=page,
        total_pages=total_pages,
        has_prev=page > 1,
        has_next=page < total_pages,
    )


@bp.route("/about")
def about():
    return render_template("about.html")


@bp.route("/contact")
def contact():
    return render_template("contact.html")


@bp.route("/robots.txt")
def robots():
    body = "\n".join(
        [
            "User-agent: *",
            "Allow: /",
            f"Sitemap: {url_for('blog.sitemap', _external=True)}",
        ]
    )
    return Response(body, mimetype="text/plain")


@bp.route("/sitemap.xml")
def sitemap():
    pages: list[str] = [
        url_for("blog.home", _external=True),
        url_for("blog.index", _external=True),
        url_for("blog.about", _external=True),
        url_for("blog.contact", _external=True),
    ]
    try:
        db = get_db()
        with db.cursor() as cur:
            cur.execute("SELECT id FROM posts ORDER BY created_at DESC LIMIT 500")
            rows = cur.fetchall()
        for row in rows:
            pages.append(url_for("blog.post_detail", post_id=row["id"], _external=True))
    except Exception:
        pass

    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for page in pages:
        lines.append(f"  <url><loc>{page}</loc></url>")
    lines.append("</urlset>")
    return Response("\n".join(lines), mimetype="application/xml")


@bp.route("/posts/<post_id>")
def post_detail(post_id: str):
    post = _fetch_post(post_id)
    if post is None:
        abort(404)
    return render_template("detail.html", post=post)


@bp.route("/create", methods=["GET", "POST"])
@login_required
def create_post():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        body = request.form.get("body", "").strip()

        if not title or not body:
            flash("Title and body are required.")
            return render_template(
                "form.html",
                page_title="Create Post",
                submit_label="Publish",
                post={"title": title, "body": body},
            )
        if len(title) > 160:
            flash("Title must be 160 characters or fewer.")
            return render_template(
                "form.html",
                page_title="Create Post",
                submit_label="Publish",
                post={"title": title, "body": body},
            )

        try:
            db = get_db()
            with db.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO posts (title, content, user_id)
                    VALUES (%s, %s, %s::uuid)
                    """,
                    (title, body, session["user"]["id"]),
                )
            db.commit()
            flash("Post published.")
            return redirect(url_for("blog.index"))
        except Exception:
            flash("Could not publish post.")

    return render_template(
        "form.html",
        page_title="Create Post",
        submit_label="Publish",
        post={"title": "", "body": ""},
    )


@bp.route("/posts/<post_id>/edit", methods=["GET", "POST"])
@login_required
def edit_post(post_id: str):
    post = _fetch_post(post_id)
    if post is None:
        abort(404)

    user_id = session.get("user", {}).get("id")
    if post.get("user_id") and str(post["user_id"]) != str(user_id):
        flash("You can edit only your own posts.")
        return redirect(url_for("blog.post_detail", post_id=post_id))

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        body = request.form.get("body", "").strip()

        if not title or not body:
            flash("Title and body are required.")
            return render_template(
                "form.html",
                page_title="Edit Post",
                submit_label="Save Changes",
                post={"id": post_id, "title": title, "body": body},
            )
        if len(title) > 160:
            flash("Title must be 160 characters or fewer.")
            return render_template(
                "form.html",
                page_title="Edit Post",
                submit_label="Save Changes",
                post={"id": post_id, "title": title, "body": body},
            )

        try:
            db = get_db()
            with db.cursor() as cur:
                cur.execute(
                    """
                    UPDATE posts
                    SET title = %s, content = %s
                    WHERE id = %s::uuid
                    """,
                    (title, body, post_id),
                )
            db.commit()
            flash("Post updated.")
            return redirect(url_for("blog.post_detail", post_id=post_id))
        except Exception:
            flash("Could not update post.")

    return render_template(
        "form.html",
        page_title="Edit Post",
        submit_label="Save Changes",
        post=post,
    )


@bp.route("/posts/<post_id>/delete", methods=["POST"])
@login_required
def delete_post(post_id: str):
    post = _fetch_post(post_id)
    if post is None:
        abort(404)

    user_id = session.get("user", {}).get("id")
    if post.get("user_id") and str(post["user_id"]) != str(user_id):
        flash("You can delete only your own posts.")
        return redirect(url_for("blog.post_detail", post_id=post_id))

    try:
        db = get_db()
        with db.cursor() as cur:
            cur.execute("DELETE FROM posts WHERE id = %s::uuid", (post_id,))
        db.commit()
        flash("Post deleted.")
    except Exception:
        flash("Could not delete post.")
    return redirect(url_for("blog.index"))


@bp.route("/auth/register", methods=["POST"])
def register():
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "").strip()
    confirm_password = request.form.get("confirm_password", "").strip()
    next_url = _safe_next_url()

    ok, message = _validate_email(email)
    if not ok:
        flash(message)
        return _auth_redirect("register")

    ok, message = _validate_password(password)
    if not ok:
        flash(message)
        return _auth_redirect("register")

    if password != confirm_password:
        flash("Passwords do not match.")
        return _auth_redirect("register")

    try:
        db = get_db()
        with db.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM users WHERE LOWER(COALESCE(email, name)) = LOWER(%s)",
                (email,),
            )
            if cur.fetchone():
                flash("An account with this email already exists.")
                return _auth_redirect("register")
            cur.execute(
                """
                INSERT INTO users (name, email, password_hash)
                VALUES (%s, %s, %s)
                RETURNING id, COALESCE(email, name) AS email
                """,
                (email, email, generate_password_hash(password)),
            )
            user = cur.fetchone()
        db.commit()
    except Exception:
        flash("Could not create account right now. Please try again.")
        return _auth_redirect("register")

    session["user"] = {"id": str(user["id"]), "email": user["email"]}
    flash("Account created and logged in.")
    return redirect(next_url)


@bp.route("/auth/login", methods=["POST"])
def login():
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "").strip()
    remember_me = request.form.get("remember_me") == "on"
    next_url = _safe_next_url()

    locked, seconds_left = _is_login_locked()
    if locked:
        flash(f"Too many failed attempts. Try again in {seconds_left} seconds.")
        return _auth_redirect("login")

    ok, message = _validate_email(email)
    if not ok:
        flash(message)
        return _auth_redirect("login")

    if not password:
        flash("Password is required.")
        return _auth_redirect("login")

    try:
        db = get_db()
        with db.cursor() as cur:
            cur.execute(
                """
                SELECT id, COALESCE(email, name) AS email, password_hash
                FROM users
                WHERE LOWER(COALESCE(email, name)) = LOWER(%s)
                """,
                (email,),
            )
            user = cur.fetchone()
    except Exception:
        flash("Login failed. Check database configuration.")
        return _auth_redirect("login")

    if not user or not check_password_hash(user["password_hash"], password):
        _record_login_failure()
        flash("Invalid email or password.")
        return _auth_redirect("login")

    _clear_login_failures()
    session.permanent = remember_me
    session["user"] = {"id": str(user["id"]), "email": user["email"]}
    flash("Logged in.")
    return redirect(next_url)


@bp.route("/auth/logout", methods=["POST"])
def logout():
    session.pop("user", None)
    flash("Logged out.")
    return redirect(url_for("blog.home"))
