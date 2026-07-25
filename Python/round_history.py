import duckdb
import pandas as pd
import numpy as np
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go


DB_PATH = r"C:\Users\gragg\Projects\enhanced_garmin_golf_analytics\DB\golf.duckdb"


# ------------------------------------------------------------
# Data loading — round history
# ------------------------------------------------------------

@st.cache_data
def load_data():
    con = duckdb.connect(DB_PATH, read_only=True)

    rounds = con.execute("""
        SELECT *
        FROM rounds_gold
        ORDER BY end_time
    """).fetchdf()

    holes = con.execute("""
        SELECT *
        FROM holes_gold
    """).fetchdf()

    con.close()

    rounds["end_time"] = pd.to_datetime(rounds["end_time"])
    rounds["date"] = rounds["end_time"].dt.date

    return rounds, holes


# ------------------------------------------------------------
# Data loading — most recent round detail
# ------------------------------------------------------------

@st.cache_data
def load_round_options():
    con = duckdb.connect(DB_PATH, read_only=True)

    options = con.execute("""
        SELECT round_id, course, tee_box, DATE(end_time) AS date
        FROM rounds_gold
        ORDER BY end_time DESC
    """).fetchdf()

    con.close()

    return options


@st.cache_data
def load_round_detail(round_id):
    con = duckdb.connect(DB_PATH, read_only=True)

    selected_round = con.execute("""
        SELECT *
        FROM rounds_gold
        WHERE round_id = ?
    """, [round_id]).fetchdf().iloc[0]

    detail = con.execute("""
        WITH selected_round AS (
            SELECT round_id, course, tee_box
            FROM rounds_gold
            WHERE round_id = ?
        ),

        best_round AS (
            SELECT r.round_id
            FROM rounds_gold r, selected_round sr
            WHERE r.round_id != sr.round_id
              AND r.course = sr.course
              AND r.tee_box = sr.tee_box
              AND r.round_type = 'ALL'
            ORDER BY r.total_score ASC
            LIMIT 1
        ),

        course_hole_avg AS (
            SELECT h.hole, AVG(h.strokes) AS avg_strokes
            FROM holes_gold h
            JOIN rounds_gold r USING (round_id)
            JOIN selected_round sr ON r.course = sr.course
            GROUP BY h.hole
        )

        SELECT
            h.hole,
            h.par,
            h.strokes,
            h.putts,
            h.penalties,
            h.GIR,
            h.BGIR,
            h.strokes - avg.avg_strokes AS diff_from_avg,
            h.strokes - best_h.strokes AS diff_from_best
        FROM holes_gold h
        JOIN selected_round sr
            ON h.round_id = sr.round_id
        JOIN course_hole_avg avg
            ON avg.hole = h.hole
        LEFT JOIN best_round br
            ON TRUE
        LEFT JOIN holes_gold best_h
            ON best_h.round_id = br.round_id
            AND best_h.hole = h.hole
        ORDER BY h.hole
    """, [round_id]).fetchdf()

    detail["running_diff_from_avg"] = detail["diff_from_avg"].cumsum()
    detail["running_diff_from_best"] = detail["diff_from_best"].cumsum()

    con.close()

    return selected_round, detail


# ------------------------------------------------------------
# Recent Round: shared chart builder
# ------------------------------------------------------------

def make_running_diff_chart(hole_x, diff_y, zero_label, value_fmt="{:+.0f}"):

    if diff_y.isna().all():
        return None

    hole_x = hole_x.tolist()
    diff_y = diff_y.tolist()

    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=hole_x,
        y=diff_y,
        mode="lines+markers",
        line=dict(color="aliceblue", width=3),
        marker=dict(color="aliceblue", size=7),
        showlegend=False,
    ))

    def banded_fill(clip, color):
        x_fill, y_fill = [], []

        for i in range(len(hole_x) - 1):
            x_fill.append(hole_x[i])
            y_fill.append(clip(diff_y[i]))

            crosses_zero = (
                (diff_y[i] < 0 < diff_y[i + 1])
                or (diff_y[i] > 0 > diff_y[i + 1])
            )
            if crosses_zero:
                frac = abs(diff_y[i]) / abs(diff_y[i + 1] - diff_y[i])
                x_cross = hole_x[i] + frac * (hole_x[i + 1] - hole_x[i])
                x_fill.append(x_cross)
                y_fill.append(0)

        x_fill.append(hole_x[-1])
        y_fill.append(clip(diff_y[-1]))

        fig.add_trace(go.Scatter(
            x=x_fill,
            y=y_fill,
            mode="lines",
            line=dict(width=0),
            fill="tozeroy",
            fillcolor=color,
            hoverinfo="skip",
            showlegend=False,
        ))

    banded_fill(lambda v: min(v, 0), "rgba(50,205,50,0.25)")
    banded_fill(lambda v: max(v, 0), "rgba(255,0,0,0.25)")

    fig.add_hline(
        y=0,
        line_dash="solid",
        line_color="darkolivegreen",
        line_width=3,
        annotation_text=zero_label,
        annotation_position="top left",
    )

    last_x, last_y = hole_x[-1], diff_y[-1]

    fig.add_trace(go.Scatter(
        x=[last_x + 0.1],
        y=[last_y],
        mode="text",
        text=[value_fmt.format(last_y)],
        textposition="middle right",
        textfont=dict(
            size=20,
            color="limegreen" if last_y <= 0 else "red"
        ),
        hoverinfo="skip",
        showlegend=False,
    ))

    fig.update_layout(
        xaxis_title="Hole",
        yaxis_title="Running Difference",
        showlegend=False,
    )

    return fig


# ------------------------------------------------------------
# Recent Round: scorecard styling
# ------------------------------------------------------------

def style_scorecard(detail_df):

    scorecard = detail_df[[
        "hole", "par", "strokes", "putts", "GIR", "BGIR", "penalties"
    ]].copy()

    scorecard["score"] = scorecard["strokes"] - scorecard["par"]

    scorecard = scorecard.rename(columns={
        "hole": "Hole",
        "par": "Par",
        "strokes": "Strokes",
        "score": "Score",
        "putts": "Putts",
        "GIR": "GIR",
        "BGIR": "BGIR",
        "penalties": "Penalties",
    })[[
        "Hole", "Par", "Strokes", "Score", "Putts", "GIR", "BGIR", "Penalties"
    ]]

    scorecard["Strokes"] = scorecard["Strokes"].astype(str)

    score_colors = {
        -2: "background-color: #006100; color: white;",
        -1: "background-color: #3B7D04; color: black;",
        0: "background-color: #6BA409; color: white;",
        1: "background-color: #ADB30B; color: black;",
        2: "background-color: #98680B; color: black;",
    }

    def highlight_score(val):
        if val >= 3:
            return "background-color: #85230B; color: white;"
        return score_colors.get(val, "")

    def highlight_gir(val):
        return "background-color: #1c7007; color: white;" if val else ""

    def highlight_bgir(val):
        return "background-color: #55a142; color: white;" if val else ""

    def highlight_penalty(val):
        return "background-color: #d32f2f; color: white;" if val > 0 else ""

    return (
        scorecard.style
        .map(highlight_gir, subset=["GIR"])
        .map(highlight_bgir, subset=["BGIR"])
        .map(highlight_penalty, subset=["Penalties"])
        .map(highlight_score, subset=["Score"])
        .format({
            "Score": lambda x: f"+{x}" if x > 0 else str(x),
            "GIR": lambda x: "✓" if x else "",
            "BGIR": lambda x: "✓" if x else "",
        })
    )


# ------------------------------------------------------------
# Recent Round: tab render function
# ------------------------------------------------------------

def render_recent_round_tab():

    round_options = load_round_options()

    round_options["label"] = (
        round_options["date"].astype(str)
        + " — "
        + round_options["course"]
        + " (" + round_options["tee_box"] + ")"
    )

    selected_label = st.selectbox(
        "Round",
        options=round_options["label"],
        index=0  # most recent round first, since options are DESC
    )

    selected_round_id = round_options.loc[
        round_options["label"] == selected_label, "round_id"
    ].iloc[0]

    selected_round_id = selected_round_id.item()

    selected_round, detail = load_round_detail(selected_round_id)

    duration = selected_round["end_time"] - selected_round["start_time"]
    total_minutes = int(duration.total_seconds() // 60)
    hours, minutes = divmod(total_minutes, 60)

    top1, top2 = st.columns([3, 1])

    with top1:
        st.metric("Course", selected_round["course"])
    with top2:
        st.metric("Tee Box", selected_round["tee_box"])

    st.divider()

    mid1, mid2, mid3, mid4, mid5 = st.columns(5)

    mid1.metric(
        "Strokes / Par",
        f"{detail['strokes'].sum():.0f}/{detail['par'].sum():.0f}"
    )
    mid2.metric(
        "Score to Par",
        f"{detail['strokes'].sum() - detail['par'].sum():+.0f}"
    )
    mid3.metric(
        "Handicap Differential",
        f"{selected_round['handicap_diff']:.2f}"
    )
    mid4.metric(
        "Putts Avg.",
        f"{detail['putts'].mean():.1f}"
    )
    mid5.metric(
        "GIR",
        f"{detail['GIR'].sum():.0f}"
    )

    bot1, bot2, bot3, bot4, bot5 = st.columns(5)

    bot1.metric("Round Duration", f"{hours}h {minutes}m")
    bot2.metric("Steps", int(selected_round["steps"]) if pd.notna(selected_round["steps"]) else "N/A")
    bot3.metric("Temp", int(selected_round["temp_f"]) if pd.notna(selected_round["temp_f"]) else "N/A")
    bot4.metric("Wind Speed", int(selected_round["wind_speed_mph"]) if pd.notna(selected_round["wind_speed_mph"]) else "N/A")
    bot5.metric("Precipitation", int(selected_round["precip_mm"]) if pd.notna(selected_round["precip_mm"]) else 0)

    st.divider()

    left, right = st.columns(2)

    with left:
        st.subheader("Score vs Best Round")
        fig_best = make_running_diff_chart(
            detail["hole"], detail["running_diff_from_best"], "Even Score"
        )
        if fig_best is not None:
            st.plotly_chart(fig_best, width="stretch")
        else:
            st.caption("No prior round on this course/tee to compare against.")

    with right:
        st.subheader("Score vs Average")
        fig_avg = make_running_diff_chart(
            detail["hole"], detail["running_diff_from_avg"], "Average Score", "{:+.1f}"
        )
        st.plotly_chart(fig_avg, width="stretch")

    st.subheader("Scorecard Detail")

    st.dataframe(
        style_scorecard(detail),
        width="stretch",
        hide_index=True,
    )


# ------------------------------------------------------------
# Page setup
# ------------------------------------------------------------

st.set_page_config(
    page_title="Golf Analytics",
    layout="wide"
)

rounds_df, holes_df = load_data()


# ------------------------------------------------------------
# Sidebar filters (apply to round-history tabs only)
# ------------------------------------------------------------

st.sidebar.header("Filters")

date_min, date_max = rounds_df["date"].min(), rounds_df["date"].max()

date_range = st.sidebar.date_input(
    "Date range",
    value=(date_min, date_max),
    min_value=date_min,
    max_value=date_max
)

all_courses = sorted(rounds_df["course"].unique())

selected_courses = st.sidebar.multiselect(
    "Courses",
    options=all_courses,
    default=all_courses
)

st.sidebar.header("Display")

x_axis_mode = st.sidebar.radio(
    "X-axis (over-time charts)",
    options=["Date", "Round Played"],
    horizontal=True
)

if len(date_range) == 2:
    start_date, end_date = date_range
else:
    start_date, end_date = date_min, date_max

mask = (
    (rounds_df["date"] >= start_date)
    & (rounds_df["date"] <= end_date)
    & (rounds_df["course"].isin(selected_courses))
)

filtered_rounds = rounds_df.loc[mask].sort_values("end_time").copy()

# Sequential round number within the current filtered view, used as
# an alternate x-axis so rounds are evenly spaced regardless of the
# actual calendar gap between them.
filtered_rounds["round_number"] = range(1, len(filtered_rounds) + 1)

filtered_holes = holes_df[
    holes_df["round_id"].isin(filtered_rounds["round_id"])
].copy()


st.title("Golf Analytics")

if filtered_rounds.empty:
    st.warning("No rounds match the current filters.")
    st.stop()


# ------------------------------------------------------------
# X-axis helpers
# ------------------------------------------------------------

def x_axis_config(use_round_number):
    """
    Returns (x_column, axis_title, hover_x_format) for the currently
    selected x-axis mode, so every over-time chart stays consistent.
    """
    if use_round_number:
        return "round_number", "Round #", "%{x}"
    return "end_time", "Date", "%{x|%Y-%m-%d}"


use_round_number = (x_axis_mode == "Round Played")
x_col, x_title, x_hover = x_axis_config(use_round_number)


def apply_round_axis(fig, round_number_series):
    """
    When in 'Round Played' mode, pin the x-axis to the actual range
    of round numbers with minimal padding, instead of letting Plotly
    auto-pad toward 0 (which visually looks like a blank leading point).
    """
    if not use_round_number:
        return

    r_min = int(round_number_series.min())
    r_max = int(round_number_series.max())

    fig.update_xaxes(
        dtick=1,
        tick0=r_min,
        range=[r_min - 0.5, r_max + 0.5]
    )


# ------------------------------------------------------------
# Top-line metrics (round history)
# ------------------------------------------------------------

latest_round_row = filtered_rounds.iloc[-1]

col1, col2, col3 = st.columns(3)

col1.metric(
    "Current Handicap",
    f"{latest_round_row['handicap_after']:.1f}"
    if pd.notna(latest_round_row["handicap_after"])
    else "N/A"
)

col2.metric(
    "Rounds in view",
    len(filtered_rounds)
)

col3.metric(
    "Best Differential",
    f"{filtered_rounds['handicap_diff'].min():.1f}"
)


# ------------------------------------------------------------
# Tabs
# ------------------------------------------------------------

tab_index, tab_courses, tab_scoring, tab_recent_round = st.tabs([
    "Handicap Index & Differentials",
    "Courses",
    "Scoring Detail",
    "Recent Round"
])


# --- Tab 1: Handicap Index + Differentials ---------------------

with tab_index:
    st.subheader("Handicap Index Over Time")

    index_history = filtered_rounds.dropna(subset=["handicap_after"])

    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=index_history[x_col],
        y=index_history["handicap_after"],
        mode="lines+markers",
        name="Handicap Index",
        line=dict(width=2, color="#1f77b4"),
        marker=dict(size=8, color="#1f77b4"),
        text=index_history["course"],
        hovertemplate=(
            f"{x_hover}<br>"
            "Index: %{y:.1f}<br>"
            "%{text}<extra></extra>"
        )
    ))

    fig.update_layout(
        yaxis_title="Handicap Index",
        xaxis_title=x_title,
        height=450
    )

    apply_round_axis(fig, index_history["round_number"])

    st.plotly_chart(fig, width="stretch")

    st.subheader("Handicap Differential History")

    diff_df = filtered_rounds.copy()

    fig_diff = go.Figure()

    fig_diff.add_trace(go.Scatter(
        x=diff_df[x_col],
        y=diff_df["handicap_diff"],
        mode="lines+markers",
        name="Handicap Differential",
        line=dict(width=2, color="#888888"),
        marker=dict(
            size=8,
            color=np.where(
                diff_df["index_round"],
                "#d62728",
                "#1f77b4"
            )
        ),
        text=diff_df["course"],
        hovertemplate=(
            f"{x_hover}<br>"
            "Diff: %{y:.1f}<br>"
            "%{text}<extra></extra>"
        )
    ))

    fig_diff.update_layout(
        xaxis_title=x_title,
        yaxis_title="Handicap Differential",
        height=450
    )

    apply_round_axis(fig_diff, diff_df["round_number"])

    st.plotly_chart(fig_diff, width="stretch")

    st.caption(
        "Red markers indicate rounds whose differential is currently "
        "one of the lowest 8 of the trailing 20 and counts toward "
        "the Handicap Index calculation."
    )


# --- Tab 2: Course breakdown -----------------------------------

with tab_courses:
    st.subheader("Rounds and Holes Played by Course")

    rounds_per_course = (
        filtered_rounds
        .groupby("course")
        .size()
        .reset_index(name="rounds_played")
    )

    holes_per_course = (
        filtered_holes
        .merge(
            filtered_rounds[["round_id", "course"]],
            on="round_id"
        )
        .groupby("course")
        .size()
        .reset_index(name="holes_played")
    )

    course_summary = rounds_per_course.merge(
        holes_per_course,
        on="course"
    ).sort_values("rounds_played", ascending=False)

    col_a, col_b = st.columns(2)

    with col_a:
        fig_rounds = px.bar(
            course_summary,
            x="course",
            y="rounds_played",
            text="rounds_played"
        )
        fig_rounds.update_layout(
            xaxis_title="",
            yaxis_title="Rounds Played",
            height=400
        )
        st.plotly_chart(fig_rounds, width="stretch")

    with col_b:
        fig_holes = px.bar(
            course_summary,
            x="course",
            y="holes_played",
            text="holes_played"
        )
        fig_holes.update_layout(
            xaxis_title="",
            yaxis_title="Holes Played",
            height=400
        )
        st.plotly_chart(fig_holes, width="stretch")

    st.subheader("Leaderboard: Top Rounds per Course")
    st.caption("Full 18 (or full 9-hole course) rounds only — round_type = 'ALL'.")

    leaderboard_n = st.slider(
        "Rounds to show per course",
        min_value=1,
        max_value=10,
        value=3
    )

    leaderboard_df = filtered_rounds[
        filtered_rounds["round_type"] == "ALL"
    ].copy()

    course_par_by_round = (
        filtered_holes
        .groupby("round_id")["par"]
        .sum()
        .reset_index(name="course_par")
    )

    leaderboard_df = leaderboard_df.merge(
        course_par_by_round,
        on="round_id",
        how="left"
    )

    leaderboard_df["net_score"] = (
        leaderboard_df["total_score"] - leaderboard_df["course_par"]
    )

    leaderboard_df["rank_in_course"] = (
        leaderboard_df
        .groupby("course")["handicap_diff"]
        .rank(method="min")
        .astype(int)
    )

    leaderboard_df = (
        leaderboard_df[leaderboard_df["rank_in_course"] <= leaderboard_n]
        .sort_values(["course", "rank_in_course"])
    )

    for course_name in course_summary["course"]:

        course_rounds = leaderboard_df[
            leaderboard_df["course"] == course_name
        ]

        if course_rounds.empty:
            continue

        st.markdown(f"**{course_name}**")

        display_cols = course_rounds[[
            "rank_in_course",
            "date",
            "handicap_diff",
            "total_score",
            "net_score",
            "tee_box"
        ]].rename(columns={
            "rank_in_course": "Rank",
            "date": "Date",
            "handicap_diff": "Differential",
            "total_score": "Gross",
            "net_score": "Net Score",
            "tee_box": "Tee"
        })

        st.dataframe(
            display_cols,
            width="stretch",
            hide_index=True
        )


# --- Tab 3: Scoring detail (from holes_gold) --------------------

with tab_scoring:
    st.subheader("GIR / BGIR Rate")

    holes_with_date = filtered_holes.merge(
        filtered_rounds[["round_id", "end_time", "course", "round_number"]],
        on="round_id"
    )

    gir_by_round = (
        holes_with_date
        .groupby(["round_id", "end_time", "round_number", "course"])
        .agg(
            gir_rate=("GIR", "mean"),
            bgir_rate=("BGIR", "mean"),
            avg_putts=("putts", "mean")
        )
        .reset_index()
        .sort_values("round_number")
    )

    fig_gir = go.Figure()
    fig_gir.add_trace(go.Scatter(
        x=gir_by_round[x_col],
        y=gir_by_round["gir_rate"] * 100,
        mode="lines+markers",
        name="GIR %",
        hovertemplate=f"{x_hover}<br>GIR: %{{y:.0f}}%<extra></extra>"
    ))
    fig_gir.add_trace(go.Scatter(
        x=gir_by_round[x_col],
        y=gir_by_round["bgir_rate"] * 100,
        mode="lines+markers",
        name="BGIR %",
        hovertemplate=f"{x_hover}<br>BGIR: %{{y:.0f}}%<extra></extra>"
    ))
    fig_gir.update_layout(
        xaxis_title=x_title,
        yaxis_title="% of Holes",
        height=400
    )

    apply_round_axis(fig_gir, gir_by_round["round_number"])

    st.plotly_chart(fig_gir, width="stretch")

    col_c, col_d = st.columns(2)

    with col_c:
        st.subheader("Putts per Round")
        fig_putts = go.Figure()
        fig_putts.add_trace(go.Scatter(
            x=gir_by_round[x_col],
            y=gir_by_round["avg_putts"],
            mode="lines+markers",
            hovertemplate=f"{x_hover}<br>Avg Putts: %{{y:.2f}}<extra></extra>"
        ))
        fig_putts.update_layout(
            xaxis_title=x_title,
            yaxis_title="Avg Putts per Hole",
            height=350
        )

        apply_round_axis(fig_putts, gir_by_round["round_number"])

        st.plotly_chart(fig_putts, width="stretch")

    with col_d:
        st.subheader("Fairway Outcomes")
        fw_counts = (
            filtered_holes["fairway_outcome"]
            .value_counts()
            .reset_index()
        )
        fw_counts.columns = ["fairway_outcome", "count"]
        fig_fw = px.pie(
            fw_counts,
            names="fairway_outcome",
            values="count",
            hole=0.4
        )
        fig_fw.update_layout(height=350)
        st.plotly_chart(fig_fw, width="stretch")

    st.subheader("Scoring Relative to Par by Hole Difficulty")

    par_perf = (
        filtered_holes
        .assign(score_to_par=filtered_holes["strokes"] - filtered_holes["par"])
        .groupby("hole_handicap")["score_to_par"]
        .mean()
        .reset_index()
    )

    fig_par = px.bar(
        par_perf,
        x="hole_handicap",
        y="score_to_par"
    )
    fig_par.update_layout(
        xaxis_title="Hole Handicap (Stroke Index)",
        yaxis_title="Avg Strokes vs Par",
        height=350
    )
    st.plotly_chart(fig_par, width="stretch")


# --- Tab 4: Recent round detail ----------------------------------

with tab_recent_round:
    render_recent_round_tab()


# ------------------------------------------------------------
# Raw data (expanded by default)
# ------------------------------------------------------------

with st.expander("View filtered round data", expanded=True):

    round_data_display = filtered_rounds.copy()
    round_data_display["handicap_change"] = (
        round_data_display["handicap_after"] - round_data_display["handicap_before"]
    )

    display_columns = [
        "date",
        "course",
        "tee_box",
        "round_type",
        "holes_completed",
        "total_score",
        "adjusted_score",
        "estimated_score",
        "handicap_diff",
        "handicap_change",
        "handicap_after",
        "index_round"
    ]

    st.dataframe(
        round_data_display[display_columns]
        .sort_values("date", ascending=False),
        width="stretch",
        hide_index=True
    )