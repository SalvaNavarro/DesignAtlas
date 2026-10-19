"""One server-owned persistent allowance; reservations are never automatically refunded.

Amounts are integer nanodollars. Keeping worst-case reservations, even on success,
is deliberately conservative and avoids refunds for uncertain provider outcomes.
"""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid

LIMIT_NANO_USD = 5_000_000_000


class BudgetUnavailable(RuntimeError):
    pass


def profile_key(profile: dict) -> str:
    return hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()


class BudgetLedger:
    def __init__(self, path, *, timeout=0.5):
        self.timeout = min(0.5, timeout)
        self.path = Path(path)
        if not self.path.is_absolute():
            raise BudgetUnavailable("An absolute persistent local ledger path is required.")
        if str(path).startswith(("\\\\", "//")):
            raise BudgetUnavailable("Use a local disk on the single budget authority, never a network SQLite file.")

    def _connect(self):
        return sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True, timeout=self.timeout)

    def open_period(self, profile: dict) -> None:
        """Operator-only initialization; refuse overlapping or differently priced periods."""
        start = datetime.fromisoformat(profile["period_start"]).timestamp()
        end = datetime.fromisoformat(profile["period_end"]).timestamp()
        if not 0 < end - start <= 32 * 86400:
            raise BudgetUnavailable("Use the actual subscription billing period, at most 32 days.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=0.5)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("CREATE TABLE IF NOT EXISTS identity (ledger_id TEXT PRIMARY KEY, subscription_id TEXT NOT NULL)")
            rows = connection.execute("SELECT ledger_id, subscription_id FROM identity").fetchall()
            identity = (profile["ledger_id"], profile["subscription_id"])
            if rows and rows != [identity]:
                raise BudgetUnavailable("Ledger identity does not match.")
            if not rows:
                connection.execute("INSERT INTO identity VALUES (?, ?)", identity)
            connection.execute("CREATE TABLE IF NOT EXISTS periods (id TEXT PRIMARY KEY, start REAL, end REAL, used INTEGER NOT NULL)")
            connection.execute("CREATE TABLE IF NOT EXISTS reservations (id TEXT PRIMARY KEY, period TEXT, amount INTEGER, created REAL)")
            key = profile_key(profile)
            overlaps = connection.execute("SELECT id FROM periods WHERE start < ? AND end > ?", (end, start)).fetchall()
            if overlaps and overlaps != [(key,)]:
                raise BudgetUnavailable("A different or overlapping billing period already exists; do not reset it.")
            connection.execute("INSERT OR IGNORE INTO periods VALUES (?, ?, ?, 0)", (key, start, end))

    def reserve(self, profile: dict, input_tokens: int, output_tokens: int) -> dict:
        if type(input_tokens) is not int or type(output_tokens) is not int or not (0 < input_tokens <= 20000 and 0 < output_tokens <= 512):
            raise BudgetUnavailable("Invalid request bounds.")
        try:
            amount = input_tokens * profile["input_nano_usd"] + output_tokens * profile["output_nano_usd"]
            if type(amount) is not int or amount <= 0:
                raise BudgetUnavailable("Unknown request pricing.")
            key = profile_key(profile)
            now = datetime.now(timezone.utc).timestamp()
            with closing(self._connect()) as connection, connection:
                connection.execute("BEGIN IMMEDIATE")
                updated = connection.execute(
                    "UPDATE periods SET used=used+? WHERE id=? AND start<=? AND end>? AND used+?<=?",
                    (amount, key, now, now, amount, LIMIT_NANO_USD))
                if updated.rowcount != 1:
                    raise BudgetUnavailable("Allowance exhausted, expired, or not initialized.")
                reservation = uuid.uuid4().hex
                connection.execute("INSERT INTO reservations VALUES (?, ?, ?, ?)", (reservation, key, amount, now))
            return {"reservation_id": reservation, "reserved_nano_usd": amount, "profile_key": key}
        except (sqlite3.Error, OSError, KeyError, TypeError) as exc:
            raise BudgetUnavailable("Shared budget accounting is unavailable.") from None
