import os
from importlib import import_module
from datetime import timedelta

from flask import Flask, render_template, session
from dotenv import load_dotenv

from .db import close_db, init_db

def _load_file_config() -> dict:
    try:
        module = import_module("local_config")
    except ModuleNotFoundError:
        return {}

    return {
        "SECRET_KEY": getattr(module, "SECRET_KEY", ""),
        "POSTGRES_URL": getattr(module, "POSTGRES_URL", ""),
    }


def create_app() -> Flask:
    load_dotenv()
    file_config = _load_file_config()

    app = Flask(__name__)
    app.config["SECRET_KEY"] = (
        os.getenv("SECRET_KEY")
        or str(file_config.get("SECRET_KEY", "")).strip()
        or "dev"
    )
    app.config["POSTGRES_URL"] = (
        os.getenv("POSTGRES_URL")
        or str(file_config.get("POSTGRES_URL", "")).strip()
    )
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=14)

    from .routes import bp
    app.register_blueprint(bp)
    app.teardown_appcontext(close_db)

    if app.config["POSTGRES_URL"]:
        with app.app_context():
            init_db()

    @app.context_processor
    def inject_auth_state():
        configured = bool(app.config["POSTGRES_URL"])
        return {
            "current_user": session.get("user"),
            "db_configured": configured,
        }

    @app.template_filter("pretty_datetime")
    def pretty_datetime(value):
        if value is None:
            return ""
        try:
            return value.strftime("%b %d, %Y at %I:%M %p")
        except Exception:
            return str(value)

    @app.errorhandler(404)
    def not_found(_):
        return render_template("404.html"), 404

    @app.errorhandler(500)
    def server_error(_):
        return render_template("500.html"), 500

    return app
