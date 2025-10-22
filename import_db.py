# import statements
import argparse
from pathlib import Path
import re
import sqlite3
import pandas as pd

# path constants
DATA_CSV = Path("data/standings.csv")
DB_PATH  = Path("data/mlb.db")

# helper functions
_MISSING_TOKENS = {"", "--", "—", "–", "NaN", "nan", "None", None}

# check for missing values
def _is_missing(val) -> bool:
    if val is None:
        return True
    s = str(val).strip()
    return s in _MISSING_TOKENS

# parse payroll strings into float millions
def parse_payroll_to_millions(raw, year: int | None) -> float | None:
    """
    Normalize 'payroll' into *millions of USD* (float).
    Handles:
      "$106,243,667"          -> 106.243667
      "80M", "80 m", "80 million" -> 80.0
      "6", "6.0", "6,0"       -> 6.0 (assume millions for modern baseball scales)
      "494,12"                -> 494.12 (treat comma as decimal if exactly two decimals)
      raw large integers      -> interpreted as dollars, converted to millions
      missing/garbage         -> None
    Robust against 2003–2004 weirdness and later seasons where payroll is entirely absent.
    """
    if _is_missing(raw):
        return None

    s = str(raw).strip()
    s_lower = s.lower()

    # explicit millions indicator
    if "million" in s_lower or "m" in s_lower:
        digits = re.sub(r"[^0-9\.,]", "", s_lower).replace(",", ".")
        try:
            v = float(digits)
            return v
        except Exception:
            return None

    # looks like dollars (has "$" or thousand commas "12,345")
    if "$" in s or re.search(r"\d,\d{3}", s):
        digits = re.sub(r"[^0-9]", "", s)
        if digits == "":
            return None
        try:
            v = float(digits)
            return v / 1_000_000.0
        except Exception:
            return None

    # fixed 2 decimals with comma "494,12"
    if re.fullmatch(r"\d{1,9},\d{2}", s):
        try:
            major, minor = s.split(",", 1)
            return float(f"{major}.{minor}")
        except Exception:
            return None

    # plain number; decide by magnitude
    s_norm = s.replace(",", ".")
    try:
        v = float(s_norm)
    except Exception:
        return None

    # If the number is large, interpret as dollars
    if v >= 100_000:
        return v / 1_000_000.0

    # small numbers (< 1000) = already millions
    if (year is None) or (year >= 1900):
        return v

    # fallback
    return v

# clean and normalize dataframe
def clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    # ensure expected columns exist, as some scrapes may omit payroll entirely
    for col in ["year","league","division","team","wins","losses","wp","gb","payroll"]:
        if col not in df.columns:
            df[col] = None

    # types of numeric columns
    df["year"] = pd.to_numeric(df["year"], errors="coerce")
    df["wins"] = pd.to_numeric(df["wins"], errors="coerce")
    df["losses"] = pd.to_numeric(df["losses"], errors="coerce")

    #  wp, normalize ".444" / "0,.444" to float
    wp_clean = df["wp"].astype(str).str.strip().str.replace(",", ".", regex=False)
    wp_clean = wp_clean.str.replace("..", ".", regex=False)
    df["wp"] = pd.to_numeric(wp_clean, errors="coerce")

    # gb, turn 11½ to 11.5 ; dashes/empties -> 0 for leader
    gb_txt = (
        df["gb"]
        .astype(str)
        .str.strip()
        .replace({"—":"0", "–":"0", "--":"0"})
        .str.replace("½", ".5", regex=False)
    )
    df["gb_num"] = pd.to_numeric(gb_txt, errors="coerce")

    # payroll_millions
    df["payroll_millions"] = [
        parse_payroll_to_millions(row.get("payroll"), int(row["year"]) if pd.notna(row["year"]) else None)
        for _, row in df.iterrows()
    ]

    # Basic sanity: drop rows without team, wins, losses
    df = df[ df["team"].astype(str).str.strip().ne("") ]
    df = df.dropna(subset=["wins","losses","year","league"])

    # normalize division text
    df["division"] = df["division"].fillna("")
    df["division"] = df["division"].replace({"": None})

    return df

# main entry point
def main():
    # argument parsing
    ap = argparse.ArgumentParser(description="Import standings CSV to SQLite")
    ap.add_argument("--csv", default=str(DATA_CSV), help="Path to standings.csv")
    ap.add_argument("--db",  default=str(DB_PATH),  help="Path to mlb.db")
    args = ap.parse_args()
    
    # paths
    csv_path = Path(args.csv)
    db_path  = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # if CSV missing, error out
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV not found: {csv_path}")
    
    # read, clean, import
    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    df = clean_dataframe(df)
    
    # import to SQLite
    with sqlite3.connect(db_path) as conn:
        df.to_sql("standings", conn, if_exists="replace", index=False)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_standings_year ON standings(year)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_standings_league ON standings(league)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_standings_team ON standings(team)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_standings_div ON standings(division)")
        conn.commit()
        
    # preview
    print(df.head(12).to_string(index=False))
    print(f"\nImported {len(df)} rows into {db_path} (table: standings)")

if __name__ == "__main__":
    main()
