import duckdb
import pandas as pd
import streamlit as st
import plotly.graph_objects as go


DB_PATH = r"C:\Users\gragg\Projects\enhanced_garmin_golf_analytics\DB\golf.duckdb"


# ------------------------------------------------------------
# Data loading
# ------------------------------------------------------------

@st.cache_data
def load_recent_round_data():
    con = duckdb.connect(DB_PATH, read_only=True)

    latest_round = con.execute("""
        SELECT *
        FROM rounds_gold
        ORDER BY end_time DESC
        LIMIT 1
    """).fetchdf().iloc[0]

    detail = con.execute("""
        WITH latest_round AS (
            SELECT round_id, course, tee_box
            FROM rounds_gold
            ORDER BY end_time DESC
            LIMIT 1
        ),

        best_round AS (
            SELECT r.round_id
            FROM rounds_gold r, latest_round lr
            WHERE r.round_id != lr.round_id
              AND r.course = lr.course
              AND r.tee_box = lr.tee_box
              AND r.round_type = 'ALL'
            ORDER BY r.total_score ASC
            LIMIT 1
        ),

        course_hole_avg AS (
            SELECT h.hole, AVG(h.strokes) AS avg_strokes
            FROM holes_gold h
            JOIN rounds_gold r USING (round_id)
            JOIN latest_round lr ON r.course = lr.course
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
        JOIN latest_round lr
            ON h.round_id = lr.round_id
        JOIN course_hole_avg avg
            ON avg.hole = h.hole
        LEFT JOIN best_round br
            ON TRUE
        LEFT JOIN holes_gold best_h
            ON best_h.round_id = br.round_id
            AND best_h.hole = h.hole
        ORDER BY h.hole
    """).fetchdf()

    detail["running_diff_from_avg"] = detail["diff_from_avg"].cumsum()
    detail["running_diff_from_best"] = detail["diff_from_best"].cumsum()

    con.close()

    return latest_round, detail


# ------------------------------------------------------------
# Shared chart builder (replaces two ~80-line duplicated blocks)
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
# Scorecard styling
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
# Tab render function
# ------------------------------------------------------------

def render_recent_round_tab():

    latest_round, detail = load_recent_round_data()

    duration = latest_round["end_time"] - latest_round["start_time"]
    total_minutes = int(duration.total_seconds() // 60)
    hours, minutes = divmod(total_minutes, 60)

    top1, top2 = st.columns([3, 1])

    with top1:
        st.metric("Course", latest_round["course"])
    with top2:
        st.metric("Tee Box", latest_round["tee_box"])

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
        f"{latest_round['handicap_diff']:.2f}"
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
    bot2.metric("Steps", int(latest_round["steps"]) if pd.notna(latest_round["steps"]) else "N/A")
    bot3.metric("Temp", int(latest_round["temp_f"]) if pd.notna(latest_round["temp_f"]) else "N/A")
    bot4.metric("Wind Speed", int(latest_round["wind_speed_mph"]) if pd.notna(latest_round["wind_speed_mph"]) else "N/A")
    bot5.metric("Precipitation", int(latest_round["precip_mm"]) if pd.notna(latest_round["precip_mm"]) else 0)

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


# Standalone entry point — remove this block once wired in as a tab
if __name__ == "__main__":
    st.set_page_config(page_title="Golf Analytics", layout="wide")
    st.title("Round Report")
    render_recent_round_tab()