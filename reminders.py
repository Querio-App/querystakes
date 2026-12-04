"""Deliver result reminders for published, unresolved bets."""

import logging
from time import time

from slack_sdk import WebClient

from app import actions, button, text_block

logger = logging.getLogger(__name__)
RETRY_SECONDS = 900


def deliver_reminders(database, installations):
    now = int(time())
    delivered = 0
    for team_id, question_id in database.due_reminders(now):
        store = database.workspace(team_id)
        try:
            installation = installations.lookup(team_id)
            if installation and send_reminder(store, WebClient(token=installation[0].bot_token, timeout=5),
                                              question_id, now):
                delivered += 1
        except Exception as error:
            logger.warning("A result reminder could not be delivered (%s)", type(error).__name__)
    return delivered


def send_reminder(store, client, question_id, now):
    with store.publishing(f"reminder:{question_id}") as acquired:
        if not acquired:
            return False
        with store.edit() as state:
            question = state.questions[question_id]
            if (not question.message_ts or question.result is not None or question.reminded_at
                    or question.check_at is None or question.check_at > now
                    or (question.reminder_attempted_at or 0) > now - RETRY_SECONDS):
                return False
            question.reminder_attempted_at = now
        client.chat_postMessage(
            channel=question.runner,
            text="Time to check a Query Stakes result",
            blocks=[
                text_block("Time to run the locked SQL and record the result."),
                text_block(question.title),
                actions(button("Record SQL result", "settle", question_id)),
            ],
        )
        with store.edit() as state:
            state.questions[question_id].reminded_at = now
        return True
