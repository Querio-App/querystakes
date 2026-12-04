"""Slack workspace installations and one-time OAuth state in Postgres."""

import json
from hashlib import sha256
from secrets import token_urlsafe

from cryptography.fernet import Fernet
from slack_bolt.error import BoltError
from slack_sdk.oauth.installation_store import Bot, InstallationStore
from slack_sdk.oauth.state_store import OAuthStateStore


class Installations(InstallationStore):
    def __init__(self, database, encryption_key):
        self.database = database
        self.cipher = Fernet(encryption_key.encode())

    def save(self, installation):
        team_id = installation.team_id
        if installation.is_enterprise_install or not team_id or not installation.bot_token:
            raise BoltError("Query Stakes requires a workspace-level installation.")
        bot = installation.to_bot()
        encrypted = self.cipher.encrypt(json.dumps(bot.to_dict_for_copying(), default=str).encode())
        with self.database.session() as connection:
            connection.execute("""
                INSERT INTO query_stakes_installations (team_id, installed_by, bot)
                VALUES (%s, %s, %s)
                ON CONFLICT (team_id) DO UPDATE
                SET installed_by = EXCLUDED.installed_by, bot = EXCLUDED.bot
            """, (team_id, installation.user_id, encrypted))
            connection.execute("""
                INSERT INTO query_stakes_workspaces (team_id) VALUES (%s)
                ON CONFLICT (team_id) DO NOTHING
            """, (team_id,))

    def lookup(self, team_id):
        with self.database.session() as connection:
            row = connection.execute("""
                SELECT installed_by, bot FROM query_stakes_installations WHERE team_id = %s
            """, (team_id,)).fetchone()
        if row:
            admin, encrypted = row
            return Bot(**json.loads(self.cipher.decrypt(bytes(encrypted)))), admin
        return None

    def find_bot(self, *, enterprise_id, team_id, is_enterprise_install=False):
        if team_id and not is_enterprise_install:
            installation = self.lookup(team_id)
            return installation[0] if installation else None
        return None


class OAuthStates(OAuthStateStore):
    def __init__(self, database):
        self.database = database

    def issue(self):
        state = token_urlsafe(32)
        with self.database.session() as connection:
            connection.execute("DELETE FROM query_stakes_oauth_states WHERE expires_at <= now()")
            connection.execute("""
                INSERT INTO query_stakes_oauth_states (digest, expires_at)
                VALUES (%s, now() + interval '10 minutes')
            """, (sha256(state.encode()).digest(),))
        return state

    def consume(self, state):
        if not state:
            return False
        with self.database.session() as connection:
            return connection.execute("""
                DELETE FROM query_stakes_oauth_states
                WHERE digest = %s AND expires_at > now() RETURNING 1
            """, (sha256(state.encode()).digest(),)).fetchone() is not None
