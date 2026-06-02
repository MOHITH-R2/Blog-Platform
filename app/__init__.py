from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from starlette.middleware.sessions import SessionMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import SECRET_KEY
from .db import init_db
from .routes import router
from .templating import render_template

def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db()
        yield

    app = FastAPI(title="Blog", lifespan=lifespan)

    app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, max_age=14 * 24 * 60 * 60)

    app.mount("/static", StaticFiles(directory="app/static"), name="static")

    app.include_router(router)

    @app.exception_handler(404)
    async def not_found_handler(request: Request, exc):
        return render_template(request, "404.html", status_code=404)

    @app.exception_handler(Exception)
    async def server_error_handler(request: Request, exc):
        import traceback
        traceback.print_exception(type(exc), exc, exc.__traceback__)
        return render_template(request, "500.html", status_code=500)

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc):
        if exc.status_code == 404:
            return render_template(request, "404.html", status_code=404)
        return render_template(request, "500.html", status_code=exc.status_code)

    return app

app = create_app()
