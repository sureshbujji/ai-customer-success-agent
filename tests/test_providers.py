import unittest

from customer_success.config import Config
from customer_success.providers import (
    FakeSummariser,
    OpenAISummariser,
    summarise_talking_points,
)


class TestFakeSummariser(unittest.TestCase):
    def test_passthrough_dedupes_and_trims(self):
        provider = FakeSummariser()
        points = ["  Ask about blockers. ", "Ask about blockers.", "", "Review goals."]
        self.assertEqual(provider.summarise(points),
                         ["Ask about blockers.", "Review goals."])

    def test_empty_input(self):
        self.assertEqual(FakeSummariser().summarise([]), [])


class TestSummariseFallback(unittest.TestCase):
    def test_failing_provider_falls_back_to_raw_points(self):
        class Broken:
            def summarise(self, points):
                raise RuntimeError("boom")

        points = ["a", "b"]
        self.assertEqual(summarise_talking_points(Broken(), points), points)

    def test_empty_result_falls_back(self):
        class Empty:
            def summarise(self, points):
                return []

        points = ["a"]
        self.assertEqual(summarise_talking_points(Empty(), points), points)

    def test_good_provider_result_used(self):
        self.assertEqual(
            summarise_talking_points(FakeSummariser(), ["x", "x", "y"]),
            ["x", "y"])


class TestOpenAISummariser(unittest.TestCase):
    def test_requires_api_key(self):
        config = Config.from_env(data_dir="/tmp/x", llm_api_key="")
        with self.assertRaises(ValueError):
            OpenAISummariser(config)

    def test_accepts_config_with_key(self):
        config = Config.from_env(data_dir="/tmp/x", llm_api_key="sk-test")
        provider = OpenAISummariser(config)
        self.assertEqual(provider.config.llm_model, "gpt-4o-mini")


if __name__ == "__main__":
    unittest.main()
