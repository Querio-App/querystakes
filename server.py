"""Public onboarding and signed Slack interactions on Vercel."""

import asyncio
import logging
import os
from contextvars import ContextVar
from functools import lru_cache, partial
from hmac import compare_digest
from urllib.parse import urlencode, urlsplit

from fastapi import BackgroundTasks, FastAPI, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from slack_bolt.oauth.callback_options import CallbackOptions
from slack_bolt.oauth.oauth_settings import OAuthSettings
from slack_bolt.request import BoltRequest
from slack_bolt.response import BoltResponse

from app import create_app
from oauth import Installations, OAuthStates
from pages import landing, onboarded, retry
from reminders import deliver_reminders
from store import Database

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
after_ack = ContextVar("after_ack")
logger = logging.getLogger(__name__)


def defer(function, *args, **kwargs):
    after_ack.get().append(partial(function, *args, **kwargs))


def callback_result(args, path):
    return BoltResponse(
        status=303,
        headers={
            "Location": path, "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "Set-Cookie": args.settings.state_utils.build_set_cookie_for_deletion(),
        },
        body="",
    )


def installed_path(args):
    installation = args.installation
    return "/installed?" + urlencode({"app": installation.app_id, "team": installation.team_id})


@lru_cache
def storage():
    database = Database(os.environ["DATABASE_URL"])
    return database, Installations(database, os.environ["INSTALLATION_ENCRYPTION_KEY"])


@lru_cache
def slack_app():
    database, installations = storage()
    oauth_settings = OAuthSettings(
        client_id=os.environ["SLACK_CLIENT_ID"],
        client_secret=os.environ["SLACK_CLIENT_SECRET"],
        scopes=["commands", "chat:write"],
        installation_store=installations,
        installation_store_bot_only=True,
        state_store=OAuthStates(database),
        state_cookie_name="__Host-query-stakes-state",
        redirect_uri=os.environ["PUBLIC_BASE_URL"].rstrip("/") + "/oauth/slack/callback",
        install_path="/install",
        install_page_rendering_enabled=False,
        redirect_uri_path="/oauth/slack/callback",
        callback_options=CallbackOptions(
            success=lambda args: callback_result(args, installed_path(args)),
            failure=lambda args: callback_result(args, "/install-help"),
        ),
    )
    return create_app(
        signing_secret=os.environ["SLACK_SIGNING_SECRET"],
        database=database,
        installations=installations,
        oauth_settings=oauth_settings,
        defer=defer,
    )


@app.get("/", response_class=HTMLResponse)
def home():
    return landing(os.getenv("PUBLIC_BASE_URL") or "https://querystakes.com")


@app.get("/health")
def health():
    return {"app": "Query Stakes"}


@app.get("/installed", response_class=HTMLResponse)
def installed(app: str = "", team: str = ""):
    return onboarded(app, team)


@app.get("/install-help", response_class=HTMLResponse)
def install_help():
    return retry()


def response_from_bolt(result):
    response = Response(content=result.body, status_code=result.status)
    for name, values in result.headers.items():
        for value in values:
            response.headers.append(name, value)
    return response


@app.get("/install")
def install(request: Request):
    base_url = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
    if not base_url:
        return HTMLResponse(retry(), status_code=503)
    if request.url.hostname != urlsplit(base_url).hostname:
        return RedirectResponse(base_url + "/install")
    try:
        result = slack_app().oauth_flow.handle_installation(BoltRequest(body="", headers=dict(request.headers)))
    except KeyError:
        return HTMLResponse(retry(), status_code=503)
    response = response_from_bolt(result)
    response.headers["cache-control"] = "no-store"
    return response


@app.get("/oauth/slack/callback")
def oauth_callback(request: Request):
    try:
        result = slack_app().oauth_flow.handle_callback(
            BoltRequest(body="", query=request.url.query, headers=dict(request.headers))
        )
    except KeyError:
        return HTMLResponse(retry(), status_code=503)
    return response_from_bolt(result)


async def run_deferred(jobs):
    for job in jobs:
        try:
            await asyncio.to_thread(job)
        except Exception as error:
            logger.error("Deferred Slack action failed (%s)", type(error).__name__)


@app.get("/api/cron/results")
def result_reminders(request: Request):
    secret = os.getenv("CRON_SECRET")
    authorization = request.headers.get("authorization", "")
    if not secret or not compare_digest(authorization.encode(), f"Bearer {secret}".encode()):
        return Response(status_code=401)
    database, installations = storage()
    return {"sent": deliver_reminders(database, installations)}


@app.post("/api/slack")
async def slack(request: Request, background_tasks: BackgroundTasks):
    raw = await request.body()
    if len(raw) > 128 * 1024:
        return Response(status_code=413)
    jobs = []
    marker = after_ack.set(jobs)
    try:
        result = await asyncio.to_thread(
            lambda: slack_app().dispatch(BoltRequest(body=raw.decode("utf-8"), headers=dict(request.headers)))
        )
    except KeyError:
        return Response("Slack setup is incomplete.", status_code=503)
    except (UnicodeError, ValueError):
        return Response(status_code=400)
    finally:
        after_ack.reset(marker)
    if jobs:
        if os.getenv("VERCEL") == "1":
            from vercel.functions import wait_until

            wait_until(run_deferred(jobs))
        else:
            background_tasks.add_task(run_deferred, jobs)
    return response_from_bolt(result)
