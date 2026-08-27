from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Iterable


CURRENCY_SYMBOLS = {"CNY": "¥", "HKD": "HK$", "USD": "$", "EUR": "€", "JPY": "¥"}


def cents_from_text(value: str) -> int:
    """Convert a user-entered monetary amount to integer cents safely."""
    amount = Decimal(value.strip()).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if amount <= 0:
        raise ValueError("金额必须大于 0")
    return int(amount * 100)


def format_money(cents: int, currency: str) -> str:
    return f"{CURRENCY_SYMBOLS.get(currency, currency + ' ')}{cents / 100:,.2f}"


def split_cents(total_cents: int, participant_ids: Iterable[int]) -> dict[int, int]:
    """Split cents exactly; the first people receive any remainder cents."""
    ids = list(dict.fromkeys(participant_ids))
    if not ids:
        raise ValueError("至少选择一位使用人")
    base, remainder = divmod(total_cents, len(ids))
    return {person_id: base + (index < remainder) for index, person_id in enumerate(ids)}


@dataclass(frozen=True)
class SummaryRow:
    person_id: int
    person_name: str
    item_name: str
    share_cents: int
    currency: str


class BillStore:
    def __init__(self, path: str | Path = "bills.db") -> None:
        self.path = str(path)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self._create_schema()

    def close(self) -> None:
        self.connection.close()

    def _create_schema(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS groups (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS people (
                id INTEGER PRIMARY KEY,
                group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
                name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY,
                group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                event_date TEXT NOT NULL,
                currency TEXT NOT NULL DEFAULT 'CNY',
                cny_rate TEXT,
                rate_source TEXT,
                rate_updated_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY,
                event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
                currency TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS item_people (
                item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
                person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
                share_cents INTEGER NOT NULL,
                PRIMARY KEY(item_id, person_id)
            );
            CREATE TABLE IF NOT EXISTS exchange_rates (
                event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
                source_currency TEXT NOT NULL,
                target_currency TEXT NOT NULL,
                rate TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(event_id, source_currency, target_currency)
            );
            CREATE TABLE IF NOT EXISTS global_exchange_rates (
                source_currency TEXT NOT NULL,
                target_currency TEXT NOT NULL,
                rate TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(source_currency, target_currency)
            );
            """
        )
        columns = {row["name"] for row in self.connection.execute("PRAGMA table_info(events)")}
        for name, definition in (
            ("cny_rate", "TEXT"),
            ("rate_source", "TEXT"),
            ("rate_updated_at", "TEXT"),
        ):
            if name not in columns:
                self.connection.execute(f"ALTER TABLE events ADD COLUMN {name} {definition}")
        item_columns = {row["name"] for row in self.connection.execute("PRAGMA table_info(items)")}
        if "currency" not in item_columns:
            self.connection.execute("ALTER TABLE items ADD COLUMN currency TEXT")
        self.connection.execute(
            """UPDATE items SET currency=(SELECT currency FROM events WHERE events.id=items.event_id)
               WHERE currency IS NULL OR currency=''"""
        )
        self.connection.commit()

    def groups(self):
        return self.connection.execute(
            """SELECT g.id, g.name, COUNT(DISTINCT p.id) AS people_count,
                      COUNT(DISTINCT e.id) AS event_count
               FROM groups g LEFT JOIN people p ON p.group_id=g.id
               LEFT JOIN events e ON e.group_id=g.id
               GROUP BY g.id ORDER BY g.created_at DESC, g.id DESC"""
        ).fetchall()

    def create_group(self, name: str, people: list[str]) -> int:
        clean = [person.strip() for person in people if person.strip()]
        if not name.strip() or len(clean) < 2:
            raise ValueError("请输入账单名称，并至少添加两个人")
        if len(set(clean)) != len(clean):
            raise ValueError("人名不能重复")
        with self.connection:
            cursor = self.connection.execute("INSERT INTO groups(name) VALUES (?)", (name.strip(),))
            group_id = cursor.lastrowid
            self.connection.executemany(
                "INSERT INTO people(group_id, name) VALUES (?, ?)",
                [(group_id, person) for person in clean],
            )
        return int(group_id)

    def group(self, group_id: int):
        return self.connection.execute("SELECT * FROM groups WHERE id=?", (group_id,)).fetchone()

    def delete_group(self, group_id: int) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM groups WHERE id=?", (group_id,))

    def people(self, group_id: int):
        return self.connection.execute("SELECT * FROM people WHERE group_id=? ORDER BY id", (group_id,)).fetchall()

    def events(self, group_id: int):
        return self.connection.execute(
            """SELECT e.*, COALESCE(SUM(i.amount_cents), 0) AS total_cents,
                      COUNT(i.id) AS item_count, COUNT(DISTINCT i.currency) AS currency_count
               FROM events e LEFT JOIN items i ON i.event_id=e.id
               WHERE e.group_id=? GROUP BY e.id
               ORDER BY e.event_date DESC, e.id DESC""",
            (group_id,),
        ).fetchall()

    def create_event(self, group_id: int, name: str, event_date: str, currency: str) -> int:
        if not name.strip():
            raise ValueError("请输入项目名称")
        with self.connection:
            cursor = self.connection.execute(
                "INSERT INTO events(group_id,name,event_date,currency) VALUES (?,?,?,?)",
                (group_id, name.strip(), event_date, currency),
            )
        return int(cursor.lastrowid)

    def event(self, event_id: int):
        return self.connection.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()

    def delete_event(self, event_id: int) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM events WHERE id=?", (event_id,))

    def add_item(self, event_id: int, name: str, amount_cents: int, person_ids: list[int], currency: str | None = None) -> int:
        if not name.strip():
            raise ValueError("请输入物品名称")
        shares = split_cents(amount_cents, person_ids)
        with self.connection:
            if currency is None:
                currency = self.event(event_id)["currency"]
            cursor = self.connection.execute(
                "INSERT INTO items(event_id,name,amount_cents,currency) VALUES (?,?,?,?)",
                (event_id, name.strip(), amount_cents, currency),
            )
            item_id = int(cursor.lastrowid)
            self.connection.executemany(
                "INSERT INTO item_people(item_id,person_id,share_cents) VALUES (?,?,?)",
                [(item_id, person_id, share) for person_id, share in shares.items()],
            )
        return item_id

    def item(self, item_id: int):
        return self.connection.execute(
            """SELECT i.*, GROUP_CONCAT(ip.person_id) AS person_ids
               FROM items i JOIN item_people ip ON ip.item_id=i.id
               WHERE i.id=? GROUP BY i.id""",
            (item_id,),
        ).fetchone()

    def update_item(self, item_id: int, name: str, amount_cents: int, person_ids: list[int], currency: str | None = None) -> None:
        if not name.strip():
            raise ValueError("请输入物品名称")
        shares = split_cents(amount_cents, person_ids)
        with self.connection:
            if currency is None:
                currency = self.item(item_id)["currency"]
            self.connection.execute(
                "UPDATE items SET name=?, amount_cents=?, currency=? WHERE id=?",
                (name.strip(), amount_cents, currency, item_id),
            )
            self.connection.execute("DELETE FROM item_people WHERE item_id=?", (item_id,))
            self.connection.executemany(
                "INSERT INTO item_people(item_id,person_id,share_cents) VALUES (?,?,?)",
                [(item_id, person_id, share) for person_id, share in shares.items()],
            )

    def update_items_currency(self, item_ids: list[int], currency: str) -> None:
        if not item_ids:
            raise ValueError("请至少选择一条消费")
        placeholders = ",".join("?" for _ in item_ids)
        with self.connection:
            self.connection.execute(
                f"UPDATE items SET currency=? WHERE id IN ({placeholders})",
                (currency, *item_ids),
            )

    def set_event_rate(self, event_id: int, rate: str, source: str, updated_at: str) -> None:
        decimal_rate = Decimal(rate)
        if decimal_rate <= 0:
            raise ValueError("汇率必须大于 0")
        with self.connection:
            self.connection.execute(
                "UPDATE events SET cny_rate=?, rate_source=?, rate_updated_at=? WHERE id=?",
                (str(decimal_rate), source, updated_at, event_id),
            )

    def saved_exchange_rates(self, event_id: int, target_currency: str) -> dict[str, Decimal]:
        rows = self.connection.execute(
            """SELECT source_currency, rate FROM exchange_rates
               WHERE event_id=? AND target_currency=?""",
            (event_id, target_currency),
        ).fetchall()
        return {row["source_currency"]: Decimal(row["rate"]) for row in rows}

    def save_exchange_rate(self, event_id: int, source_currency: str, target_currency: str, rate: str) -> None:
        decimal_rate = Decimal(rate)
        if decimal_rate <= 0:
            raise ValueError("汇率必须大于 0")
        with self.connection:
            self.connection.execute(
                """INSERT INTO exchange_rates(event_id,source_currency,target_currency,rate,updated_at)
                   VALUES (?,?,?,?,CURRENT_TIMESTAMP)
                   ON CONFLICT(event_id,source_currency,target_currency)
                   DO UPDATE SET rate=excluded.rate, updated_at=CURRENT_TIMESTAMP""",
                (event_id, source_currency, target_currency, str(decimal_rate)),
            )

    def save_global_exchange_rate(
        self, left_currency: str, left_amount: str, right_currency: str, right_amount: str
    ) -> None:
        left = Decimal(left_amount)
        right = Decimal(right_amount)
        if left <= 0 or right <= 0 or left_currency == right_currency:
            raise ValueError("币种必须不同，金额必须大于 0")
        forward = right / left
        reverse = left / right
        with self.connection:
            self.connection.executemany(
                """INSERT INTO global_exchange_rates(source_currency,target_currency,rate,updated_at)
                   VALUES (?,?,?,CURRENT_TIMESTAMP)
                   ON CONFLICT(source_currency,target_currency)
                   DO UPDATE SET rate=excluded.rate, updated_at=CURRENT_TIMESTAMP""",
                [
                    (left_currency, right_currency, str(forward)),
                    (right_currency, left_currency, str(reverse)),
                ],
            )

    def global_exchange_rates(self) -> dict[tuple[str, str], Decimal]:
        rows = self.connection.execute(
            "SELECT source_currency,target_currency,rate FROM global_exchange_rates"
        ).fetchall()
        return {
            (row["source_currency"], row["target_currency"]): Decimal(row["rate"])
            for row in rows
        }

    def resolve_global_exchange_rate(self, source: str, target: str) -> Decimal | None:
        """Resolve a direct, reverse, or multi-hop saved conversion."""
        if source == target:
            return Decimal("1")
        rates = self.global_exchange_rates()
        queue: list[tuple[str, Decimal]] = [(source, Decimal("1"))]
        visited = {source}
        while queue:
            current, accumulated = queue.pop(0)
            for (edge_source, edge_target), rate in rates.items():
                if edge_source != current or edge_target in visited:
                    continue
                converted = accumulated * rate
                if edge_target == target:
                    return converted
                visited.add(edge_target)
                queue.append((edge_target, converted))
        return None

    def items(self, event_id: int):
        return self.connection.execute(
            """SELECT i.id, i.name, i.amount_cents, i.currency,
                      GROUP_CONCAT(p.name, '、') AS people_names
               FROM items i JOIN item_people ip ON ip.item_id=i.id
               JOIN people p ON p.id=ip.person_id
               WHERE i.event_id=? GROUP BY i.id ORDER BY i.id""",
            (event_id,),
        ).fetchall()

    def delete_item(self, item_id: int) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM items WHERE id=?", (item_id,))

    def summary(self, event_id: int) -> list[SummaryRow]:
        rows = self.connection.execute(
            """SELECT p.id person_id, p.name person_name, i.name item_name,
                      ip.share_cents, i.currency
               FROM items i JOIN item_people ip ON ip.item_id=i.id
               JOIN people p ON p.id=ip.person_id
               WHERE i.event_id=? ORDER BY p.id, i.id""",
            (event_id,),
        ).fetchall()
        return [SummaryRow(**dict(row)) for row in rows]
