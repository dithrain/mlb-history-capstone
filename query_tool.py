# import statements
import argparse
import sqlite3
from pathlib import Path
import pandas as pd

# path constants 
DB_PATH = Path("data/mlb.db")

# helps to run queries
def run_query(sql: str, params=()):
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(sql, conn, params=params)

# query functions
def top_payroll(year: int, league: str, n: int):
    sql = """
    SELECT year, league, division, team, payroll_millions AS payroll_millions, wins, losses
    FROM standings
    WHERE year = ? AND league = ?
    ORDER BY payroll_millions DESC
    LIMIT ?
    """
    return run_query(sql, (year, league, n))

# payroll vs wins
def payroll_vs_wins(year: int, league: str):
    sql = """
    SELECT team, payroll_millions, wins
    FROM standings
    WHERE year = ? AND league = ? AND payroll_millions IS NOT NULL
    ORDER BY wins DESC
    """
    return run_query(sql, (year, league))

# show full standings for year + league
def show_year(year: int, league: str):
    sql = """
    SELECT year, league, division, team, wins, losses, wp, gb_num AS gb, payroll_millions
    FROM standings
    WHERE year = ? AND league = ?
    ORDER BY division, wins DESC
    """
    return run_query(sql, (year, league))

# main entry point
def main():
    ap = argparse.ArgumentParser(description="Query mlb.db")
    sub = ap.add_subparsers(dest="cmd", required=True)
    # top payroll
    p1 = sub.add_parser("top-payroll", help="Top-N (by payroll) for year+league")
    p1.add_argument("--year", type=int, required=True)
    p1.add_argument("--league", choices=["AL","NL"], required=True)
    p1.add_argument("-n", type=int, default=5)
    #payroll vs wins
    p2 = sub.add_parser("payroll-vs-wins", help="Table for payroll vs wins")
    p2.add_argument("--year", type=int, required=True)
    p2.add_argument("--league", choices=["AL","NL"], required=True)
    # show year
    p3 = sub.add_parser("show-year", help="Full standings for year+league")
    p3.add_argument("--year", type=int, required=True)
    p3.add_argument("--league", choices=["AL","NL"], required=True)

    # parse args
    args = ap.parse_args()
    
    # run appropriate commands
    if args.cmd == "top-payroll":
        print(top_payroll(args.year, args.league, args.n).to_string(index=False))
    elif args.cmd == "payroll-vs-wins":
        print(payroll_vs_wins(args.year, args.league).to_string(index=False))
    elif args.cmd == "show-year":
        print(show_year(args.year, args.league).to_string(index=False))

if __name__ == "__main__":
    main()
