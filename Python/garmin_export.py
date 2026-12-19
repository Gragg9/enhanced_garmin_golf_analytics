import glob
import json
import os
import sys

OUTPUT_DIR = r"C:\Users\gragg\Projects\enhanced_garmin_golf_analytics\Data"
DOWNLOADS_DIR = os.path.join(os.path.expanduser("~"), "Downloads")
CHECKPOINT_FILE = os.path.join(OUTPUT_DIR, "checkpoint.json")


def is_valid_scorecard_payload(data) -> bool:
    return bool(
        isinstance(data, dict)
        and data.get("scorecardDetails")
        and data.get("courseSnapshots")
    )


def get_next_id(data):
    try:
        details = data["scorecardDetails"][0]
        next_id = details.get("nextPreviousScorecardIdsApiModel", {}).get("nextScorecardId")
        return str(next_id) if next_id else None
    except Exception:
        return None


def newest_download():
    files = glob.glob(os.path.join(DOWNLOADS_DIR, "new_scorecards_*.json"))
    return max(files, key=os.path.getmtime) if files else None


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    path = sys.argv[1] if len(sys.argv) > 1 else newest_download()
    if not path or not os.path.exists(path):
        print("No new_scorecards_*.json found. Pass the file path as an argument.")
        sys.exit(1)

    print(f"Importing from {path}")
    with open(path, "r", encoding="utf-8") as f:
        items = json.load(f)

    saved = 0
    last_id = None
    last_data = None

    for item in items:
        sid = str(item.get("id"))
        data = item.get("data")
        if not is_valid_scorecard_payload(data):
            print(f"Skipping {sid}: invalid payload.")
            continue

        out_path = os.path.join(OUTPUT_DIR, f"scorecard_{sid}.json")
        existed = os.path.exists(out_path)
        with open(out_path, "w") as f:
            json.dump(data, f, indent=2)
        saved += 1
        last_id, last_data = sid, data
        print(f"{'Updated' if existed else 'Saved'} scorecard {sid}")

    if last_id:
        with open(CHECKPOINT_FILE, "w") as f:
            json.dump({"last_scorecard_id": last_id}, f, indent=2)
        print(f"\nCheckpoint set to {last_id}.")
        if get_next_id(last_data):
            print("More rounds remain: set START_ID in the console script to the "
                  f"checkpoint ({last_id}) and run it again.")
        else:
            print("Caught up to the most recent round.")

    print(f"Done. {saved} scorecard(s) written.")


if __name__ == "__main__":
    main()