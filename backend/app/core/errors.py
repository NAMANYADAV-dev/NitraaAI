"""
errors.py  -  clean error replies and clean logs.

WHAT IT DOES:
    1. SafeErrorMiddleware: if anything inside the API crashes, the visitor
       gets a calm JSON reply,
           500  {"detail": "Something went wrong ... (error id 3f9c1a2b)"}
       and the server log gets ONE line with the same id, the error's TYPE
       and WHERE in our code it happened - never the error's message.
    2. validation_error_handler: a request in the wrong shape (no file, wrong
       form field) gets one plain sentence, instead of FastAPI's technical
       list, which repeats back what was sent.

WHY:
    - An error MESSAGE can contain anything: a piece of the uploaded file,
      text from its metadata, a GPS position, a library's internals. Logs
      are kept by the host, so the "your image is not saved" promise would
      not hold if those messages went into them. The error TYPE and the
      code location (file:line of OUR code) are enough to find the bug.
    - Tracebacks and library details in a reply help attackers map the
      server. The visitor only needs "something went wrong, try again".
    - The error id lets a visitor report a problem, and you find the
      matching log line, without either side seeing private data.

WHERE IT SITS:
    Innermost, under CORS (see main.py), so even a 500 reply carries the
    CORS header and the website can show the message (otherwise the browser
    would report a vague "network error").

ALSO (Dockerfile): uvicorn runs with --no-access-log (no per-request log
lines with visitor IPs) and --no-server-header (does not announce uvicorn).
"""

import json
import logging
import secrets
import traceback

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# uvicorn's own error logger: it is already set up to print to the host's
# log, so our lines appear next to the server's start-up messages.
log = logging.getLogger("uvicorn.error")

CRASH_MESSAGE = "Something went wrong on our side while handling this request. Please try again. (error id {id})"
SHAPE_MESSAGE = 'The request was not understood. Send one image file in the form field "file".'
MAX_FRAMES = 6


def safe_summary(error: BaseException) -> str:
    """ "ValueError at app/services/x.py:12 in f <- ..." : type and place only.

    Only frames inside our own code (app/...) are kept, with paths cut to
    start at "app/". No message, no values, no local variables.
    """
    places = []
    for frame in traceback.extract_tb(error.__traceback__):
        path = frame.filename.replace("\\", "/")
        if "/app/" in path and "/site-packages/" not in path and "/.venv/" not in path:
            places.append(f"app/{path.rsplit('/app/', 1)[1]}:{frame.lineno} in {frame.name}")
    where = " <- ".join(reversed(places[-MAX_FRAMES:])) or "outside our code"
    return f"{type(error).__name__} at {where}"


class SafeErrorMiddleware:
    """Turns any crash into a clean 500 reply plus one clean log line."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def watch_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, watch_send)
        except Exception as error:
            error_id = secrets.token_hex(4)
            log.error("error id %s: %s %s: %s", error_id, scope.get("method"), scope.get("path"), safe_summary(error))
            if started:
                return              # the reply had already begun; nothing more can be sent
            body = json.dumps({"detail": CRASH_MESSAGE.format(id=error_id)}).encode()
            await send({
                "type": "http.response.start",
                "status": 500,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            })
            await send({"type": "http.response.body", "body": body})


async def validation_error_handler(_request: Request, _error: RequestValidationError) -> JSONResponse:
    """422 in plain words, without repeating what was sent."""
    return JSONResponse(status_code=422, content={"detail": SHAPE_MESSAGE})
