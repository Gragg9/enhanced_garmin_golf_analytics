# main.py

import subprocess
import sys
from pathlib import Path

import garmin_export
import json_ingest
import feed_the_duck
import gold_processing

DASHBOARD_PATH = Path(__file__).parent / "round_history.py"


def launch_dashboard():
    """Start the Streamlit dashboard and block until it's closed."""
    print("Launching dashboard...")
    try:
        subprocess.run(
            [sys.executable, "-m", "streamlit", "run", str(DASHBOARD_PATH)],
            check=True,
        )
    except KeyboardInterrupt:
        print("Dashboard stopped.")


def main():
    garmin_export.main()
    json_ingest.main()
    feed_the_duck.main()
    gold_processing.main()
    launch_dashboard()


if __name__ == "__main__":
    main()