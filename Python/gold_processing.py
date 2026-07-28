# handicap_calc.py   (rename to whatever fits your project's naming)

import duckdb
import pandas as pd
from dataclasses import dataclass
from typing import Optional
import math


DB_PATH = r"C:\Users\gragg\Projects\enhanced_garmin_golf_analytics\DB\golf.duckdb"


WHS_TABLE = {
    3: (1, -2.0),
    4: (1, -1.0),
    5: (1, 0.0),
    6: (2, -1.0),
    7: (2, 0.0),
    8: (2, 0.0),
    9: (3, 0.0),
    10: (3, 0.0),
    11: (3, 0.0),
    12: (4, 0.0),
    13: (4, 0.0),
    14: (4, 0.0),
    15: (5, 0.0),
    16: (5, 0.0),
    17: (6, 0.0),
    18: (6, 0.0),
    19: (7, 0.0),
    20: (8, 0.0),
}


# ------------------------------------------------------------
# Data classes
# ------------------------------------------------------------

@dataclass
class RoundResult:
    round_id: str
    handicap_before: Optional[float]
    handicap_after: Optional[float]
    course_handicap: Optional[int]
    adjusted_score: int
    estimated_score: float
    handicap_diff: float
    course_id: str
    course: str
    city: str
    state: str
    start_time: object
    end_time: object
    tee_box: str
    tee_rating: float
    tee_slope: float
    holes_completed: int
    round_type: str
    temp_f: Optional[float]
    wind_speed_mph: Optional[float]
    precip_mm: Optional[float]
    steps: Optional[int]
    total_score: int
    course_rank: int
    handicap_diff_rank: Optional[int] = None


@dataclass
class HoleResult:
    round_id: str
    hole: int
    par: int
    strokes: int
    hole_handicap: int
    strokes_received: int
    max_score: int
    adjusted_strokes: int
    putts: int
    penalties: int
    fairway_outcome: str
    GIR: int
    BGIR: int


# ------------------------------------------------------------
# Handicap history manager
# ------------------------------------------------------------

class HandicapHistory:

    def __init__(self):
        self.previous_diffs = []

    def handicap_before(self):
        count = min(len(self.previous_diffs), 20)

        if count < 3:
            return None

        recent = self.previous_diffs[-20:]
        best_count, adjustment = WHS_TABLE[count]
        best = sorted(recent)[:best_count]

        return round(
            (sum(best) / len(best)) + adjustment,
            1
        )

    def add_differential(self, differential):
        if differential is None or not math.isfinite(differential):
            raise ValueError(
                f"Invalid handicap differential: {differential}"
            )
        self.previous_diffs.append(differential)


# ------------------------------------------------------------
# Round processor
# ------------------------------------------------------------

class RoundProcessor:

    @staticmethod
    def effective_tee_rating(
        tee_rating,
        round_type,
        holes_completed
    ):
        """
        Course Rating for the holes actually played.

        - 18-hole round: use the full 18-hole rating.
        - Front/Back 9 of an 18-hole course: use half the rating.
        - Standalone 9-hole course: use the full 9-hole rating.
        """

        if holes_completed == 18:
            return tee_rating

        if round_type in ("FRONT_9", "BACK_9"):
            return tee_rating / 2.0

        # Standalone 9-hole course
        return tee_rating

    @staticmethod
    def calculate_course_handicap(
        handicap_index,
        tee_slope,
        tee_rating,   # expects the *effective* rating, not always full
        course_par
    ):
        if handicap_index is None:
            return None

        return round(
            (
                handicap_index * tee_slope / 113
            )
            + (
                tee_rating - course_par
            )
        )

    @staticmethod
    def calculate_strokes_received(
        course_handicap,
        hole_handicap,
        holes_completed
    ):
        """
        Allocate Course Handicap strokes by hole stroke index.

        Allocation is modulo the number of holes actually played —
        9 for a 9-hole round, 18 for an 18-hole round — not always 18.
        (Re-ranking of hole_handicap 1-9 for FRONT_9/BACK_9 rounds is
        a separate, deferred fix and not addressed here.)
        """

        if course_handicap is None:
            return 0

        divisor = holes_completed if holes_completed in (9, 18) else 18

        base = course_handicap // divisor
        extra = course_handicap % divisor

        strokes = base

        if hole_handicap <= extra:
            strokes += 1

        return strokes

    @staticmethod
    def estimate_missing_nine(
        handicap_before,
        tee_rating,
        tee_slope
    ):
        """
        Approximation of WHS expected score for missing nine holes.
        """

        expected_diff = (
            handicap_before * 0.52
            + 1.2
        )

        return (
            tee_rating / 2
            + (
                expected_diff
                * tee_slope
                / 226.0
            )
        )

    def process_round(
        self,
        round_row,
        holes,
        handicap_before
    ):

        effective_rating = self.effective_tee_rating(
            round_row.tee_rating,
            round_row.round_type,
            round_row.holes_completed
        )

        # WHS Course Handicap formula for any 9-hole round uses HALF
        # the Handicap Index, combined with the 9-hole Course Rating/
        # Slope/Par — regardless of whether it's a standalone 9-hole
        # course or the front/back of an 18-hole course.
        if round_row.holes_completed == 9 and handicap_before is not None:
            effective_handicap = handicap_before / 2.0
        else:
            effective_handicap = handicap_before

        course_handicap = self.calculate_course_handicap(
            effective_handicap,
            round_row.tee_slope,
            effective_rating,
            round_row.course_par
        )

        hole_results = []

        adjusted_score = 0

        for _, hole in holes.iterrows():

            strokes_received = self.calculate_strokes_received(
                course_handicap,
                hole.hole_handicap,
                round_row.holes_completed
            )

            if course_handicap is None:
                max_score = hole.par + 5
            else:
                max_score = (
                    hole.par
                    + 2
                    + strokes_received
                )

            adjusted_strokes = min(
                hole.strokes,
                max_score
            )

            adjusted_score += adjusted_strokes

            hole_results.append(
                HoleResult(
                    round_id=round_row.round_id,
                    hole=hole.hole,
                    par=hole.par,
                    strokes=hole.strokes,
                    hole_handicap=hole.hole_handicap,
                    strokes_received=strokes_received,
                    max_score=max_score,
                    adjusted_strokes=adjusted_strokes,
                    putts=hole.putts,
                    penalties=hole.penalties,
                    fairway_outcome=hole.fairway_outcome,
                    GIR=hole.GIR,
                    BGIR=hole.BGIR
                )
            )

        # Complete 9-hole rounds
        if round_row.holes_completed == 9:

            if handicap_before is None:
                # No handicap exists yet.
                estimated_score = adjusted_score * 2

            else:

                if round_row.round_type == "ALL":
                    # Standalone 9-hole course
                    missing_rating = round_row.tee_rating

                else:
                    # Front/back nine of an 18-hole course
                    missing_rating = round_row.tee_rating / 2.0

                estimated_score = (
                    adjusted_score
                    + missing_rating
                    + (
                        (handicap_before * 0.52 + 1.2)
                        * round_row.tee_slope
                        / 113.0
                    )
                )

        else:
            estimated_score = adjusted_score

        # Rating for the completed 18-hole round
        if round_row.holes_completed == 18:
            differential_rating = round_row.tee_rating

        elif round_row.round_type == "ALL":
            # Standalone 9-hole course (rating represents one lap)
            differential_rating = round_row.tee_rating * 2.0

        else:
            # Front/back nine of an 18-hole course
            # tee_rating already represents the full 18-hole course
            differential_rating = round_row.tee_rating

        handicap_diff = (
            (
                estimated_score
                - differential_rating
            )
            * 113.0
            / round_row.tee_slope
        )

        return (
            RoundResult(
                round_id=round_row.round_id,
                handicap_before=handicap_before,
                handicap_after=None,  # filled in by the caller once
                                       # this round's diff has been
                                       # added to history
                course_handicap=course_handicap,
                adjusted_score=adjusted_score,
                estimated_score=round(estimated_score, 1),
                handicap_diff=round(handicap_diff, 1),
                course_id=round_row.course_id,
                course=round_row.course,
                city=round_row.city,
                state=round_row.state,
                start_time=round_row.start_time,
                end_time=round_row.end_time,
                tee_box=round_row.tee_box,
                tee_rating=round_row.tee_rating,
                tee_slope=round_row.tee_slope,
                holes_completed=round_row.holes_completed,
                round_type=round_row.round_type,
                temp_f=round_row.temp_f,
                wind_speed_mph=round_row.wind_speed_mph,
                precip_mm=round_row.precip_mm,
                steps=round_row.steps,
                total_score=round_row.total_score,
                course_rank=round_row.course_rank
            ),
            hole_results
        )


# ------------------------------------------------------------
# Main execution
# ------------------------------------------------------------

def main():

    con = duckdb.connect(DB_PATH)

    try:
        rounds_df = con.execute("""
        WITH inter AS (
        SELECT
            r.round_id,
            r.course_id,
            r.course,
            r.city,
            r.state,
            r.start_time,
            r.end_time,
            r.tee_box,
            r.tee_rating,
            r.tee_slope,
            r.holes_completed,
            r.temp_f,
            r.wind_speed_mph,
            r.precip_mm,
            r.steps,
            r.round_type,
            SUM(h.strokes) AS total_score,
            SUM(h.par) AS course_par
        FROM rounds_stage r
        JOIN holes_stage h
            USING(round_id)
        GROUP BY ALL
        ORDER BY r.end_time)

        SELECT *, 
            RANK() OVER (
                PARTITION BY course
                ORDER BY total_score) AS course_rank
        FROM inter 
                                
        """).fetchdf()

        holes_df = con.execute("""
        SELECT
            round_id,
            hole,
            par,
            strokes,
            putts,
            penalties,
            hole_handicap,
            fairway_outcome,
            CASE WHEN strokes - putts <= par - 2 THEN 1 ELSE 0 END AS GIR,
            CASE WHEN strokes - putts <= par - 1 THEN 1 ELSE 0 END AS BGIR
        FROM holes_stage
        ORDER BY
            round_id,
            hole
        """).fetchdf()

        holes_by_round = {
            round_id: group.copy()
            for round_id, group
            in holes_df.groupby("round_id")
        }

        history = HandicapHistory()
        processor = RoundProcessor()

        round_results = []
        hole_results = []

        rounds_df = rounds_df.sort_values(
            "end_time"
        ).reset_index(drop=True)

        for _, round_row in rounds_df.iterrows():

            handicap_before = history.handicap_before()

            holes = holes_by_round[round_row.round_id]

            round_result, round_holes = processor.process_round(
                round_row,
                holes,
                handicap_before
            )

            history.add_differential(
                round_result.handicap_diff
            )

            # Handicap Index once this round's differential has been
            # folded into the rolling history — i.e. the "current"
            # index as of this round, vs. handicap_before which is
            # the index entering it.
            round_result.handicap_after = history.handicap_before()

            round_results.append(round_result)
            hole_results.extend(round_holes)

        # ------------------------------------------------------------
        # Write gold tables
        # ------------------------------------------------------------

        rounds_gold_df = pd.DataFrame(
            [
                vars(r)
                for r in round_results
            ]
        )

        # handicap_diff_rank can't be computed until every round has
        # been processed, so it's added as a post-process step
        # (mirrors SQL RANK() semantics: ties share a rank, next rank
        # skips accordingly).
        rounds_gold_df["handicap_diff_rank"] = (
            rounds_gold_df["handicap_diff"]
            .rank(method="min")
            .astype(int)
        )

        holes_gold_df = pd.DataFrame(
            [
                vars(h)
                for h in hole_results
            ]
        )

        con.register(
            "rounds_gold_df",
            rounds_gold_df
        )

        con.register(
            "holes_gold_df",
            holes_gold_df
        )

        con.execute("""
        CREATE OR REPLACE TABLE rounds_gold AS
        WITH base AS (
            SELECT *
            FROM rounds_gold_df
        ),
        latest_20 AS (
            SELECT round_id
            FROM base
            QUALIFY ROW_NUMBER() OVER (ORDER BY end_time DESC) <= 20
        ),
        ranked AS (
            SELECT b.round_id,
                RANK() OVER (ORDER BY b.handicap_diff) <= 8 AS index_round
            FROM base b
            JOIN latest_20
                USING (round_id)
        )
        SELECT base.*,
            COALESCE(ranked.index_round, FALSE) AS index_round
        FROM base
        LEFT JOIN ranked
            USING (round_id)
        ORDER BY handicap_diff_rank
        """)

        con.execute("""
        CREATE OR REPLACE TABLE holes_gold AS
        SELECT *
        FROM holes_gold_df
        """)

    finally:
        con.close()


if __name__ == "__main__":
    main()