# import statements
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

# page config
st.set_page_config(page_title="MLB Dashboard", layout="wide")

#path
DB_PATH = Path("data/mlb.db")

# load full standings table
@st.cache_data
def load_table():
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query("SELECT * FROM standings", conn)
# main entry point
def main():
    st.title("MLB Standings and Payroll Data")
    
    #if path missing, error out
    if not DB_PATH.exists():
        st.error("Database not found. Run `python import_db.py` first.")
        st.stop()
    # load data
    df = load_table()

    # type coercions for safety, with or without payroll)
    for c in ("year","wins","losses","wp","gb_num","payroll_millions"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
            
    # sorted years for slider
    years = sorted(df["year"].dropna().astype(int).unique())
    if not years:
        st.error("No data found in database.")
        st.stop()
    # sidebar info
    colTop1, colTop2 = st.columns([2,1])
    with colTop1:
        year = st.slider("Year", min_value=int(min(years)), max_value=int(max(years)),
                         value=int(min(years)), step=1)
    # league selector
    with colTop2:
        league = st.radio("League", options=["AL", "NL"], horizontal=True)
        
    # filter view
    view = df[(df["year"] == year) & (df["league"] == league)].copy()
    if view.empty:
        st.warning("No rows for that selection.")
        st.stop()
        
    # standings table
    st.subheader(f"Standings — {league} {year}")
    table_cols = ["division","team","wins","losses","wp","gb_num"]
    if "payroll_millions" in view.columns:
        table_cols.append("payroll_millions")

    # division table
    st.dataframe(
        view[table_cols]
        .sort_values(["division","wins"], ascending=[True, False])
        .reset_index(drop=True),
        use_container_width=True
    )
    # 2 columns, wins by team and payroll
    st.markdown("---")
    colA, colB = st.columns(2)
    
    # wins by team
    with colA:
        st.markdown("### Wins by Team")
        fig1 = px.bar(
            view.sort_values("wins", ascending=False),
            x="team", y="wins", color="division",
            title=f"{league} {year}: Wins by Team"
        )
        fig1.update_layout(xaxis_title=None)
        st.plotly_chart(fig1, use_container_width=True)
        
    # payroll vs wins
    with colB:
        if "payroll_millions" in view.columns and view["payroll_millions"].notna().any():
            st.markdown("### Payroll vs Wins (USD, Millions)")
            cleaned = view.dropna(subset=["payroll_millions"]).copy()
            fig2 = px.scatter(
                cleaned, x="payroll_millions", y="wins", color="division",
                hover_name="team", trendline="ols",
                title=f"{league} {year}: Payroll vs Wins"
            )
            fig2.update_layout(xaxis_title="Payroll (USD, Millions)", yaxis_title="Wins")
            fig2.update_xaxes(tickformat=",.1f", tickprefix="$",
                              exponentformat="none", showexponent="none")
            st.plotly_chart(fig2, use_container_width=True)
        else:
            st.markdown("### Payroll vs Wins")
            st.info("No payroll data available for this selection/year. Showing standings and trends instead.")

    st.markdown("---")
    
    # averages over time
    st.markdown(f"### {league}: Averages Over Time")
    df_league = df[df["league"] == league].copy()
    grp = df_league.groupby("year", as_index=False).agg(
        avg_wins=("wins", "mean"),
        team_count=("team", "nunique"),
        avg_payroll_millions=("payroll_millions", "mean") if "payroll_millions" in df_league.columns else ("wins","mean"),
    )
    grp = grp.sort_values("year")
    
    # two columns: avg wins and avg payroll
    c1, c2 = st.columns(2)
    with c1:
        st.plotly_chart(
            px.line(grp, x="year", y="avg_wins", markers=True, title=f"{league}: Average Wins Over Time"),
            use_container_width=True
        )
    with c2:
        if "payroll_millions" in df_league.columns and df_league["payroll_millions"].notna().any():
            fig_pay = px.line(grp, x="year", y="avg_payroll_millions",
                              markers=True, title=f"{league}: Average Payroll Over Time (USD, Millions)")
            fig_pay.update_layout(yaxis_title="Avg Payroll (M USD)")
            fig_pay.update_yaxes(tickformat=",.1f", exponentformat="none", showexponent="none")
            st.plotly_chart(fig_pay, use_container_width=True)
        else:
            st.caption("Average payroll trend unavailable: too many missing seasons.")

    st.caption("Data source: baseball-almanac.com (scraped). Dollar figures shown in **millions** when available.")

if __name__ == "__main__":
    main()
