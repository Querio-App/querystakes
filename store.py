"""Durable storage for Slack questions and scores."""

import json
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from decimal import Decimal
from threading import Lock

import psycopg
from psycopg.types.json import Jsonb

from game import Policy, Question


@dataclass
class Workspace:
    policy: Policy
    questions: dict[str, Question]

    @classmethod
    def from_record(cls, record):
        questions = {}
        for question_id, data in record.get("questions", {}).items():
            data["options"] = tuple(data["options"])
            if data["kind"] == "number":
                data["picks"] = {user: Decimal(pick) for user, pick in data["picks"].items()}
                for field in ("result", "margin"):
                    if data[field] is not None:
                        data[field] = Decimal(data[field])
            questions[question_id] = Question(**data)
        policy = record.get("policy")
        return cls(Policy(policy["max_points"], tuple(policy["numeric_rules"])) if policy else Policy(), questions)


class PostgresStore:
    def __init__(self, dsn, team_id):
        self.dsn = dsn
        self.team_id = team_id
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
                    INSERT INTO query_stakes_workspaces (team_id) VALUES (%s)
                    ON CONFLICT (team_id) DO NOTHING
                """, (self.team_id,))
            self.initialized = True

    def read(self):
        self.initialize()
        with self.connect() as connection:
            record, = connection.execute(
                "SELECT state FROM query_stakes_workspaces WHERE team_id = %s",
                (self.team_id,),
            ).fetchone()
            return Workspace.from_record(record)

    @contextmanager
    def publishing(self, question_id):
        self.initialize()
        with self.connect() as connection:
            acquired, = connection.execute(
                "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"{self.team_id}:{question_id}",),
            ).fetchone()
            yield acquired

    @contextmanager
    def edit(self):
        self.initialize()
        # One database row per pilot workspace. Serialize picks and settlement across invocations.
        with self.connect() as connection:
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
