"""Durable storage for Slack questions and scores."""

import json
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from threading import Lock

import psycopg
from psycopg.types.json import Jsonb

from game import Policy, Question


def question_from_record(data):
    data = {**data, "options": tuple(data["options"])}
    if data["kind"] == "number":
        data["picks"] = {user: Decimal(pick) for user, pick in data["picks"].items()}
        for key in ("result", "margin"):
            if data[key] is not None:
                data[key] = Decimal(data[key])
    return Question(**data)


@dataclass
class Draft:
    question: Question
    helper: str


@dataclass
class Workspace:
    policy: Policy
    questions: dict[str, Question]
    drafts: dict[str, Draft] = field(default_factory=dict)

    @classmethod
    def from_record(cls, record):
        questions = {key: question_from_record(data) for key, data in record.get("questions", {}).items()}
        drafts = {key: Draft(question_from_record(data["question"]), data["helper"])
                  for key, data in record.get("drafts", {}).items()}
        policy = record.get("policy")
        return cls(Policy(policy["max_points"], tuple(policy["numeric_rules"])) if policy else Policy(),
                   questions, drafts)


class Database:
    def __init__(self, dsn):
        self.dsn = dsn
        self.initialized = False
        self.setup_lock = Lock()

    def connect(self):
        return psycopg.connect(self.dsn, connect_timeout=3)

    def initialize(self):
        if self.initialized:
            return
        with self.setup_lock:
            if self.initialized:
                return
            with self.connect() as connection:
                connection.execute("SELECT pg_advisory_xact_lock(8225401301)")
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS query_stakes_workspaces (
                        team_id text PRIMARY KEY,
                        state jsonb NOT NULL DEFAULT '{}'::jsonb
                    )
                """)
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS query_stakes_installations (
                        team_id text PRIMARY KEY,
                        installed_by text NOT NULL,
                        bot bytea NOT NULL
                    )
                """)
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS query_stakes_oauth_states (
                        digest bytea PRIMARY KEY,
                        expires_at timestamptz NOT NULL
                    )
                """)
                has_query_lock = connection.execute("""
                    SELECT 1 FROM pg_trigger
                    WHERE tgrelid = 'query_stakes_workspaces'::regclass
                      AND tgname = 'query_stakes_lock_measurement'
                """).fetchone()
                if not has_query_lock:
                    connection.execute("""
                        CREATE FUNCTION query_stakes_protect_measurement()
                        RETURNS trigger LANGUAGE plpgsql AS $$
                        BEGIN
                            IF EXISTS (
                                SELECT 1
                                FROM jsonb_each(COALESCE(OLD.state->'questions', '{}'::jsonb))
                                    AS saved(question_id, question)
                                CROSS JOIN LATERAL (
                                    SELECT NEW.state->'questions'->saved.question_id AS question
                                ) AS updated
                                WHERE (
                                    updated.question IS NOT NULL
                                    AND (
                                        saved.question->'source' IS DISTINCT FROM updated.question->'source'
                                        OR saved.question->'sql' IS DISTINCT FROM updated.question->'sql'
                                    )
                                ) OR (
                                    saved.question->>'message_ts' IS NOT NULL
                                    AND updated.question->>'message_ts' IS NULL
                                )
                            ) THEN
                                RAISE check_violation USING
                                    MESSAGE = 'A saved prediction’s SQL and data source are locked.';
                            END IF;
                            RETURN NEW;
                        END;
                        $$
                    """)
                    connection.execute("""
                        CREATE TRIGGER query_stakes_lock_measurement
                        BEFORE UPDATE OF state ON query_stakes_workspaces
                        FOR EACH ROW EXECUTE FUNCTION query_stakes_protect_measurement()
                    """)
            self.initialized = True

    def session(self):
        self.initialize()
        return self.connect()

    def due_reminders(self, now):
        with self.session() as connection:
            return connection.execute("""
                SELECT workspace.team_id, entry.id
                FROM query_stakes_workspaces workspace
                JOIN query_stakes_installations installation USING (team_id)
                CROSS JOIN LATERAL jsonb_each(COALESCE(workspace.state->'questions', '{}'::jsonb)) AS entry(id, question)
                WHERE entry.question->>'message_ts' IS NOT NULL
                  AND entry.question->>'result' IS NULL
                  AND entry.question->>'reminded_at' IS NULL
                  AND (entry.question->>'check_at')::bigint <= %s
                  AND COALESCE((entry.question->>'reminder_attempted_at')::bigint, 0) <= %s
                ORDER BY (entry.question->>'check_at')::bigint, workspace.team_id, entry.id
                LIMIT 25
            """, (now, now - 900)).fetchall()

    def workspace(self, team_id):
        return WorkspaceStore(self, team_id)


class WorkspaceStore:
    def __init__(self, database, team_id):
        self.database = database
        self.team_id = team_id

    def read(self):
        with self.database.session() as connection:
            record, = connection.execute(
                "SELECT state FROM query_stakes_workspaces WHERE team_id = %s",
                (self.team_id,),
            ).fetchone()
            return Workspace.from_record(record)

    @contextmanager
    def publishing(self, question_id):
        with self.database.session() as connection:
            acquired, = connection.execute(
                "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"{self.team_id}:{question_id}",),
            ).fetchone()
            yield acquired

    @contextmanager
    def edit(self):
        # Serialize writes within a workspace across function invocations.
        with self.database.session() as connection:
            record, = connection.execute(
                "SELECT state FROM query_stakes_workspaces WHERE team_id = %s FOR UPDATE",
                (self.team_id,),
            ).fetchone()
            workspace = Workspace.from_record(record)
            yield workspace
            connection.execute(
                "UPDATE query_stakes_workspaces SET state = %s WHERE team_id = %s",
                (Jsonb(asdict(workspace), dumps=lambda value: json.dumps(value, default=str)), self.team_id),
            )
