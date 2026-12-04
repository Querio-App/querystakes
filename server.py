"""Vercel's HTTPS entry point for Slack."""

import asyncio
import logging
import os
from contextvars import ContextVar
from functools import lru_cache, partial

from fastapi import BackgroundTasks, FastAPI, Request, Response
from slack_bolt.request import BoltRequest

from app import create_app
from store import PostgresStore

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
after_ack = ContextVar("after_ack")
logger = logging.getLogger(__name__)


def defer(function, *args, **kwargs):
    after_ack.get().append(partial(function, *args, **kwargs))


@lru_cache
def slack_app():
    team_id = os.environ["SLACK_TEAM_ID"]
    admins = set(os.environ.get("QUERY_STAKES_ADMINS", "").replace(",", " ").split())
    return create_app(
        token=os.environ["SLACK_BOT_TOKEN"],
        signing_secret=os.environ["SLACK_SIGNING_SECRET"],
        admins=admins,
        team_id=team_id,
        store=PostgresStore(os.environ["DATABASE_URL"], team_id),
        defer=defer,
    )


@app.get("/")
def home():
    return {"name": "Query Stakes", "source": "https://github.com/Querio-App/querystakes"}


async def run_deferred(jobs):
    for job in jobs:
        try:
            await asyncio.to_thread(job)
        except Exception as error:
            logger.error("Deferred Slack action failed (%s)", type(error).__name__)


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
    return Response(
        content=result.body,
        status_code=result.status,
        headers={name: values[0] for name, values in result.headers.items()},
    )
