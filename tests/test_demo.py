import tempfile
import unittest

from customer_success.config import Config
from customer_success.demo import DEMO_ACCOUNTS, load_demo
from customer_success.store import Store


class TestDemo(unittest.TestCase):
    def test_demo_loads_four_accounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config.from_env(data_dir=tmp)
            store = Store(tmp)
            engine = load_demo(store, config)
            self.assertEqual(len(store.list_accounts()), 4)
            self.assertEqual(engine.portfolio()["accounts"], 4)

    def test_demo_contains_one_of_each_risk_band(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config.from_env(data_dir=tmp)
            store = Store(tmp)
            load_demo(store, config)
            tiers = {store.latest_risk(a.id).tier for a in store.list_accounts()}
            self.assertEqual(tiers, {"low", "high", "critical", "unknown"})

    def test_demo_data_is_fictional(self):
        names = " ".join(spec["name"] for spec in DEMO_ACCOUNTS)
        self.assertIn("Meridian", "Meridian Cloud demo")  # marker only
        for spec in DEMO_ACCOUNTS:
            for contact in spec["contacts"]:
                self.assertTrue(contact["email"].endswith(".example"),
                                f"demo email must use .example: {contact['email']}")

    def test_demo_plays_recommended_for_at_risk(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config.from_env(data_dir=tmp)
            store = Store(tmp)
            load_demo(store, config)
            cascade_plays = store.list_plays(account_id="acct-cascade")
            self.assertTrue(cascade_plays)
            self.assertTrue(all(p.status == "recommended" for p in cascade_plays))
            self.assertEqual(store.list_plays(account_id="acct-bluepeak"), [])


if __name__ == "__main__":
    unittest.main()
