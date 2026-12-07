"""Run the demo portfolio and print a summary.

    PYTHONPATH=src python3 examples/demo.py [--data-dir DIR]

With no --data-dir a temporary directory is used and discarded.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from customer_success.config import Config  # noqa: E402
from customer_success.demo import load_demo  # noqa: E402
from customer_success.store import Store  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="ai-customer-success-agent demo")
    parser.add_argument("--data-dir", default=None)
    args = parser.parse_args()
    data_dir = args.data_dir or tempfile.mkdtemp(prefix="cs-demo-")
    config = Config.from_env(data_dir=data_dir)
    engine = load_demo(Store(data_dir), config)
    rollup = engine.portfolio()
    print(f"demo data dir: {data_dir}")
    print(f"accounts: {rollup['accounts']}  total ARR: ${rollup['total_arr']:,.0f}  "
          f"ARR at risk: ${rollup['total_arr_at_risk']:,.0f}")
    for row in engine.at_risk_accounts():
        print(f"at risk: {row['account'].name} ({row['risk'].tier}) — "
              f"top driver: {row['risk'].contributors[0]['detail'] if row['risk'].contributors else '—'}")
    print("run the console with: PYTHONPATH=src python -m customer_success "
          f"--data-dir {data_dir} serve")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
