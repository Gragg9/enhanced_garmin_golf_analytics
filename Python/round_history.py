import duckdb
import pandas as pd
import numpy as np
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go


DB_PATH = r"C:\Users\gragg\Projects\enhanced_garmin_golf_analytics\DB\golf.duckdb"

def safe_mean(series):
    """Mean of non-null values, or None if nothing was recorded."""
    valid = series.dropna()
    return valid.mean() if len(valid) else None


def safe_sum(series):
    """Sum of non-null values, or None if nothing was recorded."""
    valid = series.dropna()
    return valid.sum() if len(valid) else None


def fmt(value, spec, na="N/A"):
    """Format a number, or return a placeholder for None/NaN."""
    return na if value is None or pd.isna(value) else format(value, spec)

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
            h.fairway_outcome,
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
        + " (" + round_options["tee_box"].fillna("Unknown tee") + ")"
    )

    selected_label = st.selectbox(
        "Round",
        options=round_options["label"],
        index=0
    )

    selected_round_id = round_options.loc[
        round_options["label"] == selected_label, "round_id"
    ].iloc[0].item()

    selected_round, detail = load_round_detail(selected_round_id)

    st.session_state["selected_round"] = selected_round
    st.session_state["detail"] = detail
    st.session_state["selected_round_id"] = selected_round_id

    # --- Derived values, null-safe ---------------------------------

    start, end = selected_round["start_time"], selected_round["end_time"]
    if pd.notna(start) and pd.notna(end):
        hours, minutes = divmod(int((end - start).total_seconds() // 60), 60)
        duration_label = f"{hours}h {minutes}m"
    else:
        duration_label = "N/A"

    total_strokes = safe_sum(detail["strokes"])
    total_par = safe_sum(detail["par"])
    to_par = (
        total_strokes - total_par
        if total_strokes is not None and total_par is not None else None
    )

    handicap_change = (
        selected_round["handicap_after"] - selected_round["handicap_before"]
    )

    gir_valid = int(detail["GIR"].notna().sum())
    gir_total = safe_sum(detail["GIR"])

    # --- Header -----------------------------------------------------

    top1, top2 = st.columns([3, 1])

    with top1:
        st.metric("Course", selected_round["course"])
    with top2:
        st.metric(
            "Tee Box",
            selected_round["tee_box"] if pd.notna(selected_round["tee_box"]) else "N/A"
        )

    st.divider()

    row1 = st.columns(5)

    row1[0].metric(
        "Strokes / Par",
        "N/A" if total_strokes is None else f"{total_strokes:.0f}/{total_par:.0f}"
    )
    row1[1].metric("Score to Par", fmt(to_par, "+.0f"))
    row1[2].metric("Handicap Differential", fmt(selected_round["handicap_diff"], ".2f"))
    row1[3].metric("Handicap Change", fmt(handicap_change, "+.1f"))
    row1[4].metric("Round Duration", duration_label)

    row2 = st.columns(5)

    row2[0].metric("Putts Avg.", fmt(safe_mean(detail["putts"]), ".1f"))
    row2[1].metric(
        "GIR",
        "N/A" if gir_total is None else f"{gir_total:.0f}/{gir_valid}"
    )
    row2[2].metric("Steps", fmt(selected_round["steps"], ".0f"))
    row2[3].metric("Temp", fmt(selected_round["temp_f"], ".0f"))
    row2[4].metric(
        "Index Round",
        "✓" if bool(selected_round.get("index_round", False)) else "—"
    )

    st.divider()

    # --- Running difference charts ---------------------------------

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
        if fig_avg is not None:
            st.plotly_chart(fig_avg, width="stretch")
        else:
            st.caption("No average available for this course.")

    st.divider()

    # --- GIR / BGIR Rate, season overview --------------------------

    st.subheader("GIR / BGIR Rate")

    holes_with_date = filtered_holes.merge(
        filtered_rounds[["round_id", "end_time", "course", "round_number"]],
        on="round_id"
    )

    # .mean() skips nulls, so each rate uses only holes with putt data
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

    rounds_without_putts = int(gir_by_round["gir_rate"].isna().sum())
    if rounds_without_putts:
        st.caption(
            f"{rounds_without_putts} round(s) have no putt data and aren't shown."
        )

    if gir_by_round["gir_rate"].notna().any():

        fig_gir = go.Figure()

        fig_gir.add_trace(go.Bar(
            x=gir_by_round[rnd_x_col],
            y=gir_by_round["gir_rate"] * 100,
            name="GIR %",
            marker_color="yellowgreen",
            hovertemplate=f"{rnd_x_hover}<br>GIR: %{{y:.0f}}%<extra></extra>"
        ))
        fig_gir.add_trace(go.Bar(
            x=gir_by_round[rnd_x_col],
            y=(gir_by_round["bgir_rate"] - gir_by_round["gir_rate"]) * 100,
            name="BGIR %",
            marker_color="#0d3d0e",
            hovertemplate=f"{rnd_x_hover}<br>BGIR: %{{y:.0f}}%<extra></extra>"
        ))
        fig_gir.update_layout(
            barmode="stack",
            xaxis_title=rnd_x_title,
            yaxis_title="% of Holes",
            yaxis=dict(range=[0, 101]),
            height=400
        )

        apply_round_axis(
            fig_gir, gir_by_round["round_number"], rnd_use_round_number
        )

        st.plotly_chart(fig_gir, width="stretch")
    else:
        st.info("No putt data available for the current filters.")

    col_c, col_d = st.columns(2)

    # --- Putts per round histogram ---------------------------------

    with col_c:
        st.subheader("Putts per Round")

        plot_df = gir_by_round.dropna(subset=["avg_putts"]).copy()

        if plot_df.empty:
            st.info("No putt data available for the current filters.")
        else:
            # Highlight the round selected in the dropdown, if it has putt data
            selected_row_match = gir_by_round.loc[
                gir_by_round["round_id"] == selected_round_id
            ]
            highlighted = (
                selected_row_match.iloc[0]
                if not selected_row_match.empty else None
            )
            show_marker = (
                highlighted is not None and pd.notna(highlighted["avg_putts"])
            )

            fig_putts = go.Figure()

            # Averages over 9 or 18 holes are always multiples of 1/18, so
            # bins 1/18 wide, offset by 1/36, center each bar on its value.
            bin_size = 1 / 18
            bin_offset = 1 / 36
            bin_start = plot_df["avg_putts"].min() - bin_offset
            bin_end = plot_df["avg_putts"].max() + bin_offset

            fig_putts.add_trace(go.Histogram(
                x=plot_df["avg_putts"],
                xbins=dict(start=bin_start, end=bin_end, size=bin_size),
                marker=dict(color="#0d3d0e"),
                hovertemplate="Avg Putts: %{x:.2f}<br>Rounds: %{y}<extra></extra>",
                showlegend=False,
            ))

            n_bins = max(int(round((bin_end - bin_start) / bin_size)), 1)
            bin_edges = bin_start + np.arange(n_bins + 1) * bin_size

            if show_marker:
                counts, _ = np.histogram(plot_df["avg_putts"], bins=bin_edges)
                bin_idx = int(np.clip(
                    np.searchsorted(
                        bin_edges, highlighted["avg_putts"], side="right"
                    ) - 1,
                    0,
                    n_bins - 1,
                ))
                bar_center = (bin_edges[bin_idx] + bin_edges[bin_idx + 1]) / 2
                bar_height = counts[bin_idx]

                fig_putts.add_trace(go.Scatter(
                    x=[bar_center],
                    y=[bar_height + 0.5],
                    mode="markers",
                    marker=dict(
                        symbol="triangle-down", color="yellowgreen", size=14
                    ),
                    customdata=[[
                        highlighted["end_time"].strftime("%Y-%m-%d"),
                        highlighted["course"],
                    ]],
                    hovertemplate=(
                        "Selected round<br>"
                        "%{customdata[0]}<br>"
                        "%{customdata[1]}<br>"
                        f"Avg Putts: {highlighted['avg_putts']:.2f}"
                        "<extra></extra>"
                    ),
                    showlegend=False,
                ))
            else:
                st.caption("The selected round has no putt data.")

            bin_centers = bin_start + np.arange(n_bins) * bin_size + bin_size / 2
            bin_labels = [f"{center:.2f}" for center in bin_centers]

            fig_putts.update_layout(
                xaxis_title="Avg Putts per Hole",
                yaxis_title="Rounds",
                bargap=0.05,
                height=350,
                showlegend=False,
                xaxis=dict(
                    tickvals=bin_centers,
                    ticktext=bin_labels,
                ),
            )

            st.plotly_chart(fig_putts, width="stretch")

    # --- Fairway outcomes ------------------------------------------

    with col_d:
        st.subheader("Fairway Outcomes")

        angle_map = {"LEFT": 130, "HIT": 90, "RIGHT": 50}

        # Only holes with a recorded outcome count toward the percentages
        fw_counts = (
            filtered_holes["fairway_outcome"]
            .dropna()
            .loc[lambda s: s.isin(angle_map)]
            .value_counts()
            .reset_index()
        )
        fw_counts.columns = ["fairway_outcome", "count"]

        if fw_counts.empty:
            st.info("No fairway outcome data available for the current filters.")
        else:
            fw_counts["pct"] = fw_counts["count"] / fw_counts["count"].sum() * 100
            fw_counts["angle"] = fw_counts["fairway_outcome"].map(angle_map)
            fw_counts = fw_counts.sort_values("angle")
            fw_counts["label"] = (
                fw_counts["pct"].round(0).astype(int).astype(str) + "%"
            )

            fig_fw = go.Figure()

            for _, row in fw_counts.iterrows():
                fig_fw.add_trace(go.Barpolar(
                    r=[row["pct"]],
                    theta=[row["angle"]],
                    width=[40],
                    marker_color="#0d3d0e",
                    name=row["fairway_outcome"],
                    hovertext=f"Season: {row['label']}",
                    hoverinfo="text",
                    showlegend=False
                ))

            label_r = fw_counts["pct"] + fw_counts["pct"].max() * 0.12
            fig_fw.add_trace(go.Scatterpolar(
                r=label_r,
                theta=fw_counts["angle"],
                mode="text",
                text=fw_counts["label"],
                textfont=dict(size=13, color="white"),
                showlegend=False,
                hoverinfo="skip",
            ))

            lr_counts = (
                detail["fairway_outcome"]
                .dropna()
                .loc[lambda s: s.isin(angle_map)]
                .value_counts()
                .reset_index()
            )
            lr_counts.columns = ["fairway_outcome", "count"]

            if not lr_counts.empty:
                lr_counts["pct"] = lr_counts["count"] / lr_counts["count"].sum() * 100
                lr_counts["angle"] = lr_counts["fairway_outcome"].map(angle_map)
                lr_counts = lr_counts.sort_values("angle")

                fig_fw.add_trace(go.Scatterpolar(
                    r=lr_counts["pct"],
                    theta=lr_counts["angle"],
                    mode="markers",
                    marker=dict(size=10, color="#9ACD32"),
                    name="Selected Round",
                    hovertext=[f"Selected Round: {p:.0f}%" for p in lr_counts["pct"]],
                    hoverinfo="text",
                    showlegend=True
                ))
            else:
                st.caption("The selected round has no fairway data.")

            max_r = fw_counts["pct"].max()
            if not lr_counts.empty:
                max_r = max(max_r, lr_counts["pct"].max())

            fig_fw.update_layout(
                height=350,
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                polar=dict(
                    bgcolor="rgba(0,0,0,0)",
                    sector=[0, 180],
                    hole=0,
                    radialaxis=dict(visible=False, range=[0, max_r * 1.3]),
                    angularaxis=dict(
                        rotation=0,
                        direction="counterclockwise",
                        tickmode="array",
                        tickvals=list(fw_counts["angle"]),
                        ticktext=list(fw_counts["fairway_outcome"]),
                    ),
                ),
                legend=dict(
                    orientation="h", yanchor="bottom", y=-0.2,
                    xanchor="center", x=0.5
                ),
            )

            st.plotly_chart(fig_fw, width="stretch")

    st.divider()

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

st.sidebar.header("Display")

x_axis_mode = st.sidebar.radio(
    "X-axis for Index Chart",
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

# Fixed round-number axis config for every chart EXCEPT Handicap Index Over Time
rnd_x_col, rnd_x_title, rnd_x_hover = x_axis_config(True)
rnd_use_round_number = True


def apply_round_axis(fig, round_number_series, use_round_number):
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

def add_recent20_line(fig, plot_df, x_col, use_round_number):
    """
    Draws a vertical marker between the 20th and 21st most recent rounds
    (i.e. between the oldest round counted in the trailing 20, and the
    round just before it), so it's visually unambiguous which side is
    "in" the window.
    """
    n = len(plot_df)
    cutoff_n = n - 20

    if cutoff_n <= 0:
        return  # fewer than 20 rounds in view, nothing to mark

    plot_df = plot_df.sort_values("end_time")  # guarantee chart order

    x_before = plot_df.iloc[cutoff_n - 1][x_col]  # 21st-most-recent round
    x_after = plot_df.iloc[cutoff_n][x_col]        # 20th-most-recent round

    if use_round_number:
        x_val = (int(x_before) + int(x_after)) / 2
    else:
        x_before = pd.Timestamp(x_before)
        x_after = pd.Timestamp(x_after)
        x_val = x_before + (x_after - x_before) / 2
        x_val = x_val.to_pydatetime()

    fig.add_vline(
        x=x_val,
        line_dash="dot",
        line_color="gray",
        annotation_text="Last 20 rounds →",
        annotation_position="top",
    )

BAR_SCROLL_THRESHOLD = 30  # once round count exceeds this, add a range slider
BAR_VISIBLE_WINDOW = 20    # default zoomed-in window size when the slider appears


def configure_bar_axis(fig, plot_df, x_col, use_round_number):
    """
    Adjusts bar spacing based on how many rounds are in view, and adds
    a range slider (initially zoomed to the most recent BAR_VISIBLE_WINDOW
    rounds) once the round count exceeds BAR_SCROLL_THRESHOLD.
    """
    n = len(plot_df)

    if n <= 15:
        bargap = 0.4
    elif n <= 40:
        bargap = 0.25
    else:
        bargap = 0.1

    fig.update_layout(bargap=bargap)

    if n <= BAR_SCROLL_THRESHOLD:
        return

    plot_df_sorted = plot_df.sort_values("end_time")
    window_start = plot_df_sorted.iloc[max(n - BAR_VISIBLE_WINDOW, 0)][x_col]
    window_end = plot_df_sorted.iloc[-1][x_col]

    if use_round_number:
        x_range = [window_start - 0.5, window_end + 0.5]
    else:
        x_range = [window_start, window_end]

    fig.update_xaxes(
        rangeslider_visible=True,
        range=x_range,
    )

# ------------------------------------------------------------
# Top-line metrics (round history)
# ------------------------------------------------------------

latest_round_row = filtered_rounds.iloc[-1]

col1, col2, col3 = st.columns(3)

col1.metric("Current Handicap", fmt(latest_round_row["handicap_after"], ".1f"))
col2.metric("Rounds in view", len(filtered_rounds))
col3.metric("Best Differential", fmt(filtered_rounds["handicap_diff"].min(), ".1f"))


# ------------------------------------------------------------
# Tabs
# ------------------------------------------------------------

tab_index, tab_courses, tab_recent_round = st.tabs([
    "Handicap Index & Differentials",
    "Courses",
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
        line=dict(width=2, color="darkolivegreen"),
        marker=dict(size=8, color="darkolivegreen"),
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

    apply_round_axis(fig, index_history["round_number"], use_round_number)

    st.plotly_chart(fig, width="stretch")
#---------------------------------------------
st.subheader("Handicap Differential History")

diff_df = filtered_rounds.dropna(subset=["handicap_diff"]).copy()

fig_diff = go.Figure()

fig_diff.add_trace(go.Bar(
    x=diff_df[rnd_x_col],
    y=diff_df["handicap_diff"],
    name="Handicap Differential",
    marker=dict(
        color=np.where(
            diff_df["index_round"],
            "yellowgreen",
            "#0d3d0e"
        )
    ),
    text=diff_df["handicap_diff"],
    texttemplate="%{text:.1f}",
    textposition="outside",
    textfont=dict(color="white"),
    customdata=np.stack([
        diff_df["date"].astype(str),
        diff_df["course"],
        diff_df["total_score"]
    ], axis=-1),
    hovertemplate=(
        "%{customdata[0]}<br>"
        "%{customdata[1]}<br>"
        "Score: %{customdata[2]}<br>"
        "Diff: %{y:.1f}<extra></extra>"
    )
))

fig_diff.update_layout(
    xaxis_title=rnd_x_title,
    yaxis_title="Handicap Differential",
    height=600
)

if pd.notna(latest_round_row["handicap_after"]):
    fig_diff.add_hline(
        y=latest_round_row["handicap_after"],
        line_dash="solid",
        line_color="white",
        line_width=0.8,
    )

apply_round_axis(fig_diff, diff_df["round_number"], rnd_use_round_number)
add_recent20_line(fig_diff, diff_df, rnd_x_col, rnd_use_round_number)
configure_bar_axis(fig_diff, diff_df, rnd_x_col, rnd_use_round_number)

st.plotly_chart(fig_diff, width="stretch")

st.caption(
    "Highlighted bars indicate rounds whose differential is currently "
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

    leaderboard_df = leaderboard_df.dropna(subset=["handicap_diff"])
    leaderboard_df["rank_in_course"] = (
        leaderboard_df.groupby("course")["handicap_diff"]
        .rank(method="min")
        .astype("Int64")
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