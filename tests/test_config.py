import os
import unittest

from customer_success.config import Config
from customer_success.errors import ConfigError


class TestConfigDefaults(unittest.TestCase):
    def test_defaults(self):
        cfg = Config.from_env(data_dir="/tmp/x")
        self.assertEqual(cfg.data_dir, "/tmp/x")
        self.assertAlmostEqual(cfg.weight_usage, 0.35)
        self.assertAlmostEqual(cfg.weight_support, 0.25)
        self.assertAlmostEqual(cfg.weight_billing, 0.20)
        self.assertAlmostEqual(cfg.weight_engagement, 0.20)
        self.assertEqual(cfg.min_signal_groups, 2)
        self.assertEqual(cfg.renewal_soon_days, 30)
        self.assertEqual(cfg.alert_cooldown_hours, 24)
        cfg.validate()  # defaults are valid

    def test_kwargs_win_over_env(self):
        os.environ["CS_AGENT_WEIGHT_USAGE"] = "0.5"
        try:
            cfg = Config.from_env(data_dir="/tmp/x", weight_usage=0.1)
            self.assertAlmostEqual(cfg.weight_usage, 0.1)
        finally:
            del os.environ["CS_AGENT_WEIGHT_USAGE"]

    def test_env_vars_applied(self):
        os.environ["CS_AGENT_RENEWAL_SOON_DAYS"] = "14"
        os.environ["CS_AGENT_LLM_MODEL"] = "gpt-x"
        try:
            cfg = Config.from_env(data_dir="/tmp/x")
            self.assertEqual(cfg.renewal_soon_days, 14)
            self.assertEqual(cfg.llm_model, "gpt-x")
        finally:
            del os.environ["CS_AGENT_RENEWAL_SOON_DAYS"]
            del os.environ["CS_AGENT_LLM_MODEL"]

    def test_bad_env_value_falls_back_to_default(self):
        os.environ["CS_AGENT_WEIGHT_USAGE"] = "not-a-number"
        try:
            cfg = Config.from_env(data_dir="/tmp/x")
            self.assertAlmostEqual(cfg.weight_usage, 0.35)
        finally:
            del os.environ["CS_AGENT_WEIGHT_USAGE"]

    def test_negative_weights_rejected(self):
        with self.assertRaises(ConfigError):
            Config.from_env(data_dir="/tmp/x", weight_usage=-1.0).validate()

    def test_zero_total_weight_rejected(self):
        with self.assertRaises(ConfigError):
            Config.from_env(data_dir="/tmp/x", weight_usage=0.0, weight_support=0.0,
                            weight_billing=0.0, weight_engagement=0.0).validate()

    def test_min_signal_groups_bounds(self):
        with self.assertRaises(ConfigError):
            Config.from_env(data_dir="/tmp/x", min_signal_groups=5).validate()
        with self.assertRaises(ConfigError):
            Config.from_env(data_dir="/tmp/x", min_signal_groups=0).validate()

    def test_inverted_tier_cutoffs_rejected(self):
        with self.assertRaises(ConfigError):
            Config.from_env(data_dir="/tmp/x", tier_low_min=50.0,
                            tier_medium_min=60.0).validate()

    def test_negative_cooldown_rejected(self):
        with self.assertRaises(ConfigError):
            Config.from_env(data_dir="/tmp/x", alert_cooldown_hours=-1).validate()


if __name__ == "__main__":
    unittest.main()
