import json
from datetime import datetime
from zoneinfo import ZoneInfo

# Pin positions are real, copied from your Garmin exports. Weather is looked
# up from hole 1's pin at the round's start time, and our start times are
# placeholders (noon), so pins stay off unless you want approximate weather.
INCLUDE_PINS = False

# Every round is assumed to be played from the Red tees, as in your exports.
COURSES = {
    "Hodge": {
        "courseGlobalId": 6640, "courseSnapshotId": 542456,
        "name": "Hodge Park Golf Course",
        "holePars": "443444344453444354",
        "city": "Kansas City", "state": "MO",
        "tee": {"name": "Red", "rating": 63.7, "slope": 102},
        "holeHandicaps": "031713070115110905041410021808061216",
    },
    "Minor": {
        "courseGlobalId": 8947, "courseSnapshotId": 230964,
        "name": "Minor Park Golf Course",
        "holePars": "434345444443454344",
        "city": "Kansas City", "state": "MO",
        "tee": {"name": "Red", "rating": 63.3, "slope": 103},
        "holeHandicaps": "171513050109071103080214180612101604",
    },
}

HODGE_PINS = [
    (468238640, -1127381200), (468268704, -1127372480),
    (468267104, -1127354208), (468306816, -1127357056),
    (468305952, -1127293392), (468342192, -1127289552),
    (468326432, -1127313648), (468320544, -1127362992),
    (468276160, -1127382944), (468319792, -1127394416),
    (468363552, -1127408032), (468384464, -1127423968),
    (468354272, -1127389312), (468384688, -1127385296),
    (468358016, -1127344320), (468342048, -1127333072),
    (468323408, -1127376544), (468287232, -1127391232),
]
MINOR_PINS = [
    (464336416, -1128391888), (464340064, -1128407840),
    (464324784, -1128378352), (464319840, -1128348032),
    (464353024, -1128324784), (464314576, -1128336032),
    (464319120, -1128379408), (464320576, -1128425120),
    (464359488, -1128412928), (464394672, -1128382944),
    (464368160, -1128399200), (464380320, -1128386976),
    (464371664, -1128356048), (464325632, -1128356544),
    (464361168, -1128367200), (464372896, -1128382064),
    (464334624, -1128374720), (464362416, -1128401600),
]
PINS = {"Hodge": HODGE_PINS, "Minor": MINOR_PINS}

ROUNDS = [  # course, date, strokes per hole (9 or 18 values)
    ("Hodge", "2026-03-07", [6, 7, 7, 10, 10, 6, 5, 6, 6]),
    ("Minor", "2026-03-19", [6, 7, 5, 6, 7, 7, 9, 9, 6]),
    ("Hodge", "2026-03-28", [8, 7, 5, 8, 9, 7, 5, 6, 7,
                             7, 8, 4, 7, 9, 9, 5, 8, 9]),
    ("Minor", "2025-09-10", [7, 6, 7, 5, 6, 8, 7, 7, 7,
                             7, 8, 5, 8, 7, 7, 7, 6, 8]),
    ("Hodge", "2025-10-26", [8, 6, 7, 7, 8, 9, 5, 7, 8]),
    ("Hodge", "2025-12-11", [6, 6, 7, 7, 8, 8, 6, 6, 7,
                             8, 6, 4, 6, 6, 7, 3, 7, 7]),
]

NOT_TRACKED = [
    "fairwaysRecorded", "fairwaysHit", "fairwaysLeft", "fairwaysRight",
    "greensInRegulation", "greensRecorded", "putts", "meanPuttsPerHole",
    "upsAndDowns", "chips",
]

TZ = ZoneInfo("America/Chicago")
UTC = ZoneInfo("UTC")


def stats(results):
    """results is a list of (strokes, par) pairs."""
    strokes = sum(s for s, _ in results)
    diffs = [s - p for s, p in results]
    to_par = sum(diffs)
    return {
        "holesPlayed": len(results),
        "strokes": strokes,
        "handicappedStrokes": strokes,
        "scoreWithHandicap": to_par,
        "scoreWithoutHandicap": to_par,
        "holesUnderPar": sum(d < 0 for d in diffs),
        "holesPar": sum(d == 0 for d in diffs),
        "holesBogey": sum(d == 1 for d in diffs),
        "holesOverBogey": sum(d >= 2 for d in diffs),
        "holesBirdie": sum(d == -1 for d in diffs),
        "holesEagle": sum(d == -2 for d in diffs),
        "holesDoubleEagleOrUnder": sum(d <= -3 for d in diffs),
        **{key: None for key in NOT_TRACKED},
    }


def timestamps(date, hour):
    """Return (UTC string, local string) for an hour on a given date."""
    local = datetime.fromisoformat(f"{date}T{hour:02d}:00:00").replace(tzinfo=TZ)
    utc = local.astimezone(UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.000Z"), local.isoformat()


def build_holes(key, scores, modified):
    """Hole entries shaped like Garmin's. Unrecorded keys (putts, penalties,
    fairwayShotOutcome) are omitted, as Garmin does when it has no value."""
    holes = []
    for n, strokes in enumerate(scores, start=1):
        hole = {
            "number": n,
            "strokes": strokes,
            "handicapScore": strokes,  # player handicap 0
            "lastModifiedDt": modified,
        }
        if INCLUDE_PINS:
            hole["pinPositionLat"], hole["pinPositionLon"] = PINS[key][n - 1]
        holes.append(hole)
    return holes


for i, (key, date, scores) in enumerate(ROUNDS, start=1):
    course = COURSES[key]
    tee = course["tee"]
    pars = [int(p) for p in course["holePars"]]
    results = list(zip(scores, pars))  # 9-hole rounds are holes 1-9
    totals = stats(results)

    start_utc, start_local = timestamps(date, 12)  # noon is a placeholder
    end_utc, end_local = timestamps(date, 16)      # 4:00 PM

    links = {}
    if i > 1:
        links["previousScorecardId"] = i - 1
    if i < len(ROUNDS):
        links["nextScorecardId"] = i + 1

    data = {
        "scorecardDetails": [{
            "scorecard": {
                "id": i,
                "customerId": "",
                "playerProfileId": 144971908,
                "roundPlayerName": "Nicholas Gragg",
                "courseGlobalId": course["courseGlobalId"],
                "courseSnapshotId": course["courseSnapshotId"],
                "frontNineGlobalCourseId": course["courseGlobalId"],
                "scoreType": "STROKE_PLAY",
                "useHandicapScoring": True,
                "useStrokeCounting": True,
                "startTime": start_utc,
                "formattedStartTime": start_local,
                "endTime": end_utc,
                "formattedEndTime": end_local,
                "roundType": "ALL" if len(scores) == 18 else "FRONT_9",
                "inProgress": False,
                "excludeFromStats": False,
                "holesCompleted": len(scores),
                "publicRound": False,
                "score": totals["scoreWithoutHandicap"],
                "playerHandicap": 0,
                "courseHandicapStr": course["holeHandicaps"],
                "teeBox": tee["name"],
                "handicapType": "MEN",
                "teeBoxRating": tee["rating"],
                "teeBoxSlope": tee["slope"],
                "lastModifiedDt": end_utc,
                "sensorOnPutter": False,
                "handicappedStrokes": totals["strokes"],
                "strokes": totals["strokes"],
                "holes": build_holes(key, scores, end_utc),
            },
            "scorecardStats": {
                "frontNine": stats(results[:9]),
                "backNine": stats(results[9:]),
                "round": totals,
            },
            "nextPreviousScorecardIdsApiModel": links,
        }],
        "courseSnapshots": [{
            "courseGlobalId": course["courseGlobalId"],
            "courseSnapshotId": course["courseSnapshotId"],
            "name": course["name"],
            "holePars": course["holePars"],
            "city": course["city"],
            "state": course["state"],
            "frontNinePar": sum(pars[:9]),
            "backNinePar": sum(pars[9:]),
            "roundPar": sum(pars),
            "tees": [{
                "name": tee["name"], "handicapType": "MEN",
                "rating": tee["rating"], "slope": tee["slope"],
                "holeHandicaps": course["holeHandicaps"],
            }],
        }],
    }

    with open(f"scorecard_{i}.json", "w") as f:
        json.dump(data, f, indent=2)

print(f"Wrote {len(ROUNDS)} files")