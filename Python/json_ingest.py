import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from timezonefinder import TimezoneFinder

from weather import semicircles_to_degrees, get_weather_near_point

_tf = TimezoneFinder()  # expensive to init — module-level, not per-call

NO_WEATHER = {"temp_f": None, "wind_speed_mph": None, "precip_mm": None}


@dataclass
class ParsedHole:
    hole: int
    par: int
    strokes: int

    putts: int | None
    penalties: int
    fairway_outcome: str | None
    hole_handicap: int | None


@dataclass
class ParsedRound:
    """Represents one Garmin scorecard."""

    round_id: int
    course_id: int | None

    course: str
    city: str
    state: str

    start_time: datetime
    end_time: datetime | None

    tee_box: str | None

    tee_rating: float | None
    tee_slope: int | None

    holes_completed: int

    strokes: int | None
    score_to_par: int | None
    front_strokes: int | None
    back_strokes: int | None

    steps: int | None

    round_type: str | None

    holes: list[ParsedHole]

    # Weather at hole 1 / tee time
    temp_f: float | None = None
    wind_speed_mph: float | None = None
    precip_mm: float | None = None


def read_raw_json(json_path: str) -> dict:
    """Load the Garmin export."""
    with open(json_path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_course_lookup(data: dict) -> dict[int | None, dict]:
    """Build a lookup of course metadata."""
    return {
        course["courseGlobalId"]: course
        for course in data["courseSnapshots"]
    }


def parse_timestamp(value: str | None) -> datetime | None:
    """Parse a Garmin UTC timestamp, if present."""
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def parse_course_handicaps(course_handicap_str: str | None) -> list[int]:
    """Parse Garmin's fixed-width course handicap string."""
    if not course_handicap_str:
        return []

    if len(course_handicap_str) % 2 != 0:
        raise ValueError(
            f"Invalid handicap string length: {len(course_handicap_str)}"
        )

    return [
        int(course_handicap_str[i:i + 2])
        for i in range(0, len(course_handicap_str), 2)
    ]


def parse_holes(scorecard: dict, course_snapshot: dict) -> list[ParsedHole]:
    """Parse all completed holes for a scorecard."""
    holes = []
    hole_pars = course_snapshot["holePars"]
    hole_handicaps = parse_course_handicaps(
        scorecard.get("courseHandicapStr")
    )

    for hole in scorecard.get("holes", []):
        if hole.get("strokes") is None:
            continue

        hole_number = hole["number"]

        holes.append(
            ParsedHole(
                hole=hole_number,
                par=int(hole_pars[hole_number - 1]),
                strokes=hole["strokes"],
                putts=hole.get("putts"),
                penalties=hole.get("penalties", 0),
                fairway_outcome=hole.get("fairwayShotOutcome"),
                hole_handicap=(
                    hole_handicaps[hole_number - 1] if hole_handicaps else None
                ),
            )
        )

    return holes


def get_nine_strokes(detail: dict, nine: str) -> int | None:
    """Strokes for 'frontNine' or 'backNine', or None if not played."""
    stats = detail.get("scorecardStats", {}).get(nine, {})
    if not stats.get("holesPlayed"):
        return None
    return stats.get("strokes")


def get_hole_one_pin(scorecard: dict) -> tuple[int, int] | None:
    """Get (lat, lon) in Garmin semicircle format from hole 1, if present."""
    for hole in scorecard.get("holes", []):
        if hole["number"] == 1:
            lat = hole.get("pinPositionLat")
            lon = hole.get("pinPositionLon")
            if lat is not None and lon is not None:
                return lat, lon
            return None
    return None


def fetch_round_weather(scorecard: dict, start_time: datetime) -> dict:
    """Look up weather at hole 1's pin location around tee time. Never raises."""
    pin = get_hole_one_pin(scorecard)
    if pin is None:
        return dict(NO_WEATHER)

    lat_semicircles, lon_semicircles = pin
    lat = semicircles_to_degrees(lat_semicircles)
    lon = semicircles_to_degrees(lon_semicircles)

    tz_name = _tf.timezone_at(lat=lat, lng=lon)
    if tz_name is None:
        print(f"Could not resolve timezone for round {scorecard.get('id')} at ({lat:.4f}, {lon:.4f})")
        return dict(NO_WEATHER)

    # start_time is tz-aware UTC; convert to the course's actual local time
    local_start = start_time.astimezone(ZoneInfo(tz_name)).replace(tzinfo=None)

    try:
        return get_weather_near_point(lat_semicircles, lon_semicircles, local_start)
    except ValueError as e:
        print(f"Weather lookup failed for round {scorecard.get('id')}: {e}")
        return dict(NO_WEATHER)


def parse_round(detail: dict, course_lookup: dict[int | None, dict]) -> ParsedRound:
    """Parse one scorecard."""
    scorecard = detail["scorecard"]
    course_id = scorecard.get("courseGlobalId")
    course = course_lookup[course_id]

    start_time = parse_timestamp(scorecard["startTime"])
    end_time = parse_timestamp(scorecard.get("endTime"))

    weather = fetch_round_weather(scorecard, start_time)

    return ParsedRound(
        round_id=scorecard["id"],
        course_id=course_id,

        course=course["name"],
        city=course["city"],
        state=course["state"],

        start_time=start_time,
        end_time=end_time,

        tee_box=scorecard.get("teeBox"),

        tee_rating=scorecard.get("teeBoxRating"),
        tee_slope=scorecard.get("teeBoxSlope"),

        holes_completed=scorecard["holesCompleted"],

        strokes=scorecard.get("strokes"),
        score_to_par=scorecard.get("score"),
        front_strokes=get_nine_strokes(detail, "frontNine"),
        back_strokes=get_nine_strokes(detail, "backNine"),

        round_type=scorecard.get("roundType"),

        holes=parse_holes(scorecard, course),

        temp_f=weather["temp_f"],
        wind_speed_mph=weather["wind_speed_mph"],
        precip_mm=weather["precip_mm"],

        steps=scorecard.get("stepsTaken"),
    )


def parse_export(json_path: str) -> list[ParsedRound]:
    """Parse an entire Garmin export."""
    data = read_raw_json(json_path)
    course_lookup = build_course_lookup(data)

    return [
        parse_round(detail, course_lookup)
        for detail in data["scorecardDetails"]
    ]


def round_to_dict(r: ParsedRound) -> dict:
    return {
        "round_id": r.round_id,
        "course_id": r.course_id,
        "course": r.course,
        "city": r.city,
        "state": r.state,
        "start_time": r.start_time,
        "end_time": r.end_time,
        "tee_box": r.tee_box,
        "tee_rating": r.tee_rating,
        "tee_slope": r.tee_slope,
        "holes_completed": r.holes_completed,
        "strokes": r.strokes,
        "score_to_par": r.score_to_par,
        "front_strokes": r.front_strokes,
        "back_strokes": r.back_strokes,
        "temp_f": r.temp_f,
        "wind_speed_mph": r.wind_speed_mph,
        "precip_mm": r.precip_mm,
        "steps": r.steps,
        "round_type": r.round_type,
    }


def holes_to_dicts(r: ParsedRound) -> list[dict]:
    return [
        {
            "round_id": r.round_id,
            "hole": h.hole,
            "par": h.par,
            "strokes": h.strokes,
            "putts": h.putts,
            "penalties": h.penalties,
            "hole_handicap": h.hole_handicap,
            "fairway_outcome": h.fairway_outcome,
        }
        for h in r.holes
    ]

def main():
    data_dir = Path(r"C:\Users\gragg\Projects\enhanced_garmin_golf_analytics\Data")
    json_files = sorted(data_dir.glob("scorecard_*.json"))

    if not json_files:
        raise FileNotFoundError(f"No JSON files found in {data_dir}")

    for json_file in json_files:
        rounds = parse_export(json_file)
        print(f"Parsed {len(rounds)} rounds from {json_file.name}")


if __name__ == "__main__":
    main()