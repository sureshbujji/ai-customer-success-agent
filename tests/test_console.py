import unittest

from customer_success.console import render_console


class TestConsole(unittest.TestCase):
    def test_console_is_standalone_html(self):
        html = render_console()
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("Customer Success Console", html)
        # No external assets: no CDN links, no external scripts/styles.
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        self.assertNotIn("<script src=", html)
        self.assertNotIn("<link ", html)

    def test_console_calls_the_api(self):
        html = render_console()
        for endpoint in ("/api/portfolio", "/api/accounts", "/api/at-risk",
                         "/api/alerts", "/api/audit"):
            self.assertIn(endpoint, html)

    def test_console_is_light_theme(self):
        html = render_console()
        self.assertIn("#f7f8fa", html)  # light page background


if __name__ == "__main__":
    unittest.main()
