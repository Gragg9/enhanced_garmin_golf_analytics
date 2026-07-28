# main.py

import garmin_export
import json_ingest
import feed_the_duck
import gold_processing

def main():
    garmin_export.main()
    json_ingest.main()
    feed_the_duck.main()
    gold_processing.main()

if __name__ == "__main__":
    main()