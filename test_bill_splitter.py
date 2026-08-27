import tempfile
import unittest
from pathlib import Path

from bill_splitter import BillStore, cents_from_text, split_cents
from storage import migrate_legacy_database


class SplitTests(unittest.TestCase):
    def test_money_rounding(self):
        self.assertEqual(cents_from_text("12.345"), 1235)

    def test_split_keeps_exact_total(self):
        shares = split_cents(1000, [1, 2, 3])
        self.assertEqual(shares, {1: 334, 2: 333, 3: 333})
        self.assertEqual(sum(shares.values()), 1000)

    def test_full_workflow(self):
        with tempfile.TemporaryDirectory() as folder:
            store = BillStore(Path(folder) / "test.db")
            group = store.create_group("旅行", ["甲", "乙", "丙"])
            people = [row["id"] for row in store.people(group)]
            event = store.create_event(group, "晚餐", "2026-08-27", "HKD")
            store.add_item(event, "物品 A", 1200, people[:2], "HKD")
            store.add_item(event, "物品 B", 3000, people, "CNY")
            first_item = store.items(event)[0]
            store.update_item(first_item["id"], "物品 A（已修改）", 1400, people[:2], "USD")
            self.assertEqual(store.item(first_item["id"])["currency"], "USD")
            store.update_items_currency([row["id"] for row in store.items(event)], "EUR")
            self.assertEqual({row["currency"] for row in store.items(event)}, {"EUR"})
            totals = {}
            for row in store.summary(event):
                totals[row.person_name] = totals.get(row.person_name, 0) + row.share_cents
            self.assertEqual(totals, {"甲": 1700, "乙": 1700, "丙": 1000})
            store.set_event_rate(event, "0.92", "微信实际汇率（手动）", "2026-08-27T12:00:00+08:00")
            self.assertEqual(store.event(event)["cny_rate"], "0.92")
            store.save_exchange_rate(event, "HKD", "CNY", "0.918")
            self.assertEqual(store.saved_exchange_rates(event, "CNY"), {"HKD": __import__("decimal").Decimal("0.918")})
            Decimal = __import__("decimal").Decimal
            store.save_global_exchange_rate("CNY", "100", "HKD", "108.5")
            self.assertEqual(store.resolve_global_exchange_rate("CNY", "HKD"), Decimal("1.085"))
            self.assertEqual(store.resolve_global_exchange_rate("HKD", "CNY"), Decimal("100") / Decimal("108.5"))
            store.save_global_exchange_rate("HKD", "10", "USD", "1.28")
            self.assertEqual(store.resolve_global_exchange_rate("CNY", "USD"), Decimal("1.085") * Decimal("0.128"))
            store.close()

    def test_delete_event_and_group_cascade(self):
        with tempfile.TemporaryDirectory() as folder:
            store = BillStore(Path(folder) / "delete.db")
            group = store.create_group("待删除", ["甲", "乙"])
            people = [row["id"] for row in store.people(group)]
            event = store.create_event(group, "项目", "2026-08-27", "CNY")
            store.add_item(event, "消费", 1000, people, "CNY")
            store.delete_event(event)
            self.assertEqual(len(store.events(group)), 0)
            event = store.create_event(group, "项目二", "2026-08-27", "CNY")
            store.add_item(event, "消费二", 1000, people, "CNY")
            store.delete_group(group)
            self.assertIsNone(store.group(group))
            self.assertIsNone(store.event(event))
            store.close()

    def test_legacy_database_migration(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            legacy = root / "bills.db"
            legacy.write_bytes(b"database")
            # Keep the test isolated by replacing the destination helper's globals.
            from unittest.mock import patch
            with patch("storage.database_path", return_value=root / "ASBS" / "bills.db"):
                (root / "ASBS").mkdir()
                destination = migrate_legacy_database(root)
            self.assertEqual(destination.read_bytes(), b"database")
            self.assertFalse(legacy.exists())


if __name__ == "__main__":
    unittest.main()
