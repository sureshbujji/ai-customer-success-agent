import subprocess
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class TestGoldenEval(unittest.TestCase):
    def test_golden_eval_passes(self):
        result = subprocess.run(
            [sys.executable, str(PROJECT_ROOT / "eval" / "golden_eval.py")],
            capture_output=True, text=True, cwd=str(PROJECT_ROOT))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("10/10 golden checks passed", result.stdout)


if __name__ == "__main__":
    unittest.main()
