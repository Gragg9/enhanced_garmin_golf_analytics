# ============================================================
# GOLF HANDICAP / SCORE CALCULATOR
# ============================================================
#
# Edit ONLY the variables in the USER INPUTS section.
#
# Uses:
#   Differential = (Score - Course Rating) * 113 / Slope
#
# ============================================================

# ============================================================
# USER INPUTS
# ============================================================

# ------------------------------------------------------------
# COURSE DEFINITIONS
# ------------------------------------------------------------

COURSE_A_NAME = "Hodge Park"
COURSE_A_HOLES = 18
COURSE_A_PAR = 70
COURSE_A_RATING = 63.7
COURSE_A_SLOPE = 107

COURSE_B_NAME = "The Rock"
COURSE_B_HOLES = 9
COURSE_B_PAR = 27
COURSE_B_RATING = 26.3
COURSE_B_SLOPE = 80

COURSE_C_NAME = "Minor Park"
COURSE_C_HOLES = 18
COURSE_C_PAR = 70
COURSE_C_RATING = 63.3
COURSE_C_SLOPE = 103

COURSE_D_NAME = "The River"
COURSE_D_HOLES = 9
COURSE_D_PAR = 35
COURSE_D_RATING = 31
COURSE_D_SLOPE = 115


# ------------------------------------------------------------
# QUESTION 1
# ------------------------------------------------------------

SCORE_1 = 37
COURSE_1 = "B"


# ------------------------------------------------------------
# QUESTION 2
# ------------------------------------------------------------

EQUIVALENT_SCORE = 39
EQUIVALENT_FROM_COURSE = "B"


# ------------------------------------------------------------
# QUESTION 3:
# Find the score required on each course for a
# particular handicap differential
# ------------------------------------------------------------

TARGET_DIFFERENTIAL = 35


# ============================================================
# COURSE SETUP
# ============================================================

COURSES = {
    "A": {
        "name": COURSE_A_NAME,
        "holes": COURSE_A_HOLES,
        "par": COURSE_A_PAR,
        "rating": COURSE_A_RATING,
        "slope": COURSE_A_SLOPE,
    },

    "B": {
        "name": COURSE_B_NAME,
        "holes": COURSE_B_HOLES,
        "par": COURSE_B_PAR,
        "rating": COURSE_B_RATING,
        "slope": COURSE_B_SLOPE,
    },

    "C": {
        "name": COURSE_C_NAME,
        "holes": COURSE_C_HOLES,
        "par": COURSE_C_PAR,
        "rating": COURSE_C_RATING,
        "slope": COURSE_C_SLOPE,
    },

    "D": {
        "name": COURSE_D_NAME,
        "holes": COURSE_D_HOLES,
        "par": COURSE_D_PAR,
        "rating": COURSE_D_RATING,
        "slope": COURSE_D_SLOPE,
    },
}


# ============================================================
# FUNCTIONS
# ============================================================

def get_course(course_id):
    """Return course information using its ID."""

    if course_id not in COURSES:
        raise ValueError(
            f"Unknown course '{course_id}'. "
            f"Available courses: {list(COURSES.keys())}"
        )

    return COURSES[course_id]

def score_differential(score, course_id):
    """
    Calculate an estimated Score Differential.

    9-hole courses are converted to an 18-hole equivalent
    by doubling the score and Course Rating.
    """

    course = get_course(course_id)

    if course["holes"] == 9:
        score *= 2
        rating = course["rating"] * 2
    else:
        rating = course["rating"]

    return (
        (score - rating)
        * 113
        / course["slope"]
    )


def score_for_differential(differential, course_id):
    """
    Calculate the estimated score required on a course
    to produce a specified differential.
    """

    course = get_course(course_id)

    rating = course["rating"]

    if course["holes"] == 9:
        rating *= 2

    score = (
        rating
        + differential * course["slope"] / 113
    )

    if course["holes"] == 9:
        score /= 2

    return score


def equivalent_score(score, from_course, to_course):
    """
    Calculate the score on one course that produces the
    same differential as a given score on another course.
    """

    differential = score_differential(
        score,
        from_course
    )

    return score_for_differential(
        differential,
        to_course
    )


# ============================================================
# OUTPUT
# ============================================================

print("=" * 60)
print("GOLF HANDICAP / SCORE CALCULATOR")
print("=" * 60)


# ------------------------------------------------------------
# QUESTION 1 OUTPUT
# ------------------------------------------------------------

course = get_course(COURSE_1)

differential = score_differential(
    SCORE_1,
    COURSE_1
)

print("\n1. SCORE DIFFERENTIAL")
print("-" * 60)

print(
    f"{SCORE_1} on {course['name']} "
    f"(Rating {course['rating']}, "
    f"Slope {course['slope']})"
)

print(f"Differential: {differential:.2f}")

# ------------------------------------------------------------
# QUESTION 2 OUTPUT
# ------------------------------------------------------------

from_course = get_course(EQUIVALENT_FROM_COURSE)

print("\n2. EQUIVALENT SCORES")
print("-" * 60)

print(
    f"{EQUIVALENT_SCORE} on {from_course['name']} "
    f"is equivalent to:"
)

for course_id, course in COURSES.items():

    # Don't compare the course against itself
    if course_id == EQUIVALENT_FROM_COURSE:
        continue

    equivalent = equivalent_score(
        EQUIVALENT_SCORE,
        EQUIVALENT_FROM_COURSE,
        course_id
    )

    print(
        f"  {course['name']}: {equivalent:.1f}"
    )

# ------------------------------------------------------------
# QUESTION 3 OUTPUT
# ------------------------------------------------------------

print("\n3. SCORE REQUIRED FOR TARGET DIFFERENTIAL")
print("-" * 60)

print(
    f"Target differential: {TARGET_DIFFERENTIAL:.1f}"
)

for course_id, course in COURSES.items():

    score = score_for_differential(
        TARGET_DIFFERENTIAL,
        course_id
    )

    print(
        f"{course['name']}: {score:.1f}"
    )


print("\n" + "=" * 60)