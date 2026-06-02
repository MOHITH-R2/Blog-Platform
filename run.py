import os
import threading
import webbrowser
import socket
import contextlib

import uvicorn

from app import app

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "5000"))

def _get_available_port(host: str, port: int) -> int:
    """Return the requested port if available, otherwise an available ephemeral port.

    This function attempts to bind a temporary socket to the requested (host, port).
    If binding fails (port in use), it asks the OS for an ephemeral port and
    returns that instead.
    """
    with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, port))
            return port
        except OSError:
            with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s2:
                s2.bind((host, 0))
                return s2.getsockname()[1]

PORT = _get_available_port(HOST, PORT)
URL = f"http://{HOST}:{PORT}"
OPEN_BROWSER = os.getenv("OPEN_BROWSER", "1").lower() in {"1", "true", "yes", "on"}


def open_browser() -> None:
    webbrowser.open_new_tab(URL)


if __name__ == "__main__":
    if OPEN_BROWSER:
        threading.Timer(1.5, open_browser).start()
    uvicorn.run(app, host=HOST, port=PORT)
