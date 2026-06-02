from fastapi.templating import Jinja2Templates
from jinja2 import pass_context
from fastapi import Request
from urllib.parse import urlencode
from .config import DATABASE_PATH

templates = Jinja2Templates(directory="app/templates")

@pass_context
def get_flashed_messages(context_dict):
    request = context_dict.get("request")
    if request and hasattr(request, "session"):
        flashes = request.session.pop("_flashes", [])
        return [f["message"] for f in flashes]
    return []

def pretty_datetime(value):
    if value is None:
        return ""
    try:
        return value.strftime("%b %d, %Y at %I:%M %p")
    except Exception:
        return str(value)

def compact_number(value):
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return "0"
    if number >= 1_000_000:
        compact = f"{number / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return f"{compact}M"
    if number >= 1_000:
        compact = f"{number / 1_000:.1f}".rstrip("0").rstrip(".")
        return f"{compact}K"
    return str(number)

templates.env.globals["get_flashed_messages"] = get_flashed_messages
templates.env.filters["pretty_datetime"] = pretty_datetime
templates.env.filters["compact_number"] = compact_number

def render_template(request: Request, name: str, status_code: int = 200, **context):
    ctx = {"request": request}
    ctx.update(context)
    ctx["current_user"] = request.session.get("user")
    ctx["db_configured"] = bool(DATABASE_PATH)
    
    def url_for(endpoint_name, **params):
        if "." in endpoint_name:
            endpoint_name = endpoint_name.split(".")[-1]
        
        if endpoint_name == "static":
            filename = params.pop("filename", "")
            url = request.url_for("static", path=filename)
            query = {key: value for key, value in params.items() if value not in (None, "")}
            if not query:
                return str(url)
            if hasattr(url, "include_query_params"):
                return str(url.include_query_params(**query))
            separator = "&" if "?" in str(url) else "?"
            return f"{url}{separator}{urlencode(query)}"

        path_param_names = set()
        for route in request.app.routes:
            if getattr(route, "name", None) == endpoint_name:
                path_param_names = set(getattr(route, "param_convertors", {}).keys())
                break

        path_params = {
            key: value
            for key, value in params.items()
            if key in path_param_names and value not in (None, "")
        }
        query_params = {
            key: value
            for key, value in params.items()
            if key not in path_param_names and value not in (None, "")
        }
        
        try:
            url = request.url_for(endpoint_name, **path_params)
            if query_params:
                separator = "&" if "?" in str(url) else "?"
                return f"{url}{separator}{urlencode(query_params)}"
            return str(url)
        except Exception:
            return ""
    
    ctx["url_for"] = url_for
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)
