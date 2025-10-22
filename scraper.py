# import statements
import re
import csv
import time
import random
import argparse
from pathlib import Path
from typing import List, Dict, Optional

import requests
from bs4 import BeautifulSoup

# selenium statements for optional use
try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.chrome.options import Options as ChromeOptions
    HAVE_SELENIUM = True
except Exception:
    HAVE_SELENIUM = False

BASE = "https://www.baseball-almanac.com/yearly/yr{year}{code}.shtml"
HEADERS_POOL = [
    # desktop & mobile UAs
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_6_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1",
]

#fetching functions

# url construction
def url_for(year: int, league: str) -> str:
    code = "a" if league.upper() == "AL" else "n"
    return BASE.format(year=year, code=code)

# debug HTML saving
def save_debug_html(year: int, league: str, html: str, tag: str):
    Path("debug").mkdir(exist_ok=True)
    p = Path(f"debug/yr{year}_{league}_{tag}.html")
    p.write_text(html, encoding="utf-8")
    print(f"[debug] wrote {p}")

# requests fetching with retries
def fetch_requests(url: str, tries: int = 3, timeout: int = 20) -> Optional[str]:
    for attempt in range(1, tries + 1):
        try:
            headers = {"User-Agent": random.choice(HEADERS_POOL), "Referer": "https://www.baseball-almanac.com/"}
            r = requests.get(url, headers=headers, timeout=timeout)
            if r.status_code == 200 and r.text:
                return r.text
            # Sometimes CDN returns 2xx with empty body; brief backoff
            time.sleep(1.2 * attempt)
        except requests.RequestException:
            time.sleep(1.2 * attempt)
    return None

def get_driver(headless: bool = True):
    if not HAVE_SELENIUM:
        raise RuntimeError("Selenium not installed. Use --engine requests, or pip install selenium.")
    opts = ChromeOptions()
    if headless:
        opts.add_argument("--headless=new")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument(f"--user-agent={random.choice(HEADERS_POOL)}")
    driver = webdriver.Chrome(options=opts)
    driver.set_page_load_timeout(45)
    return driver

def fetch_selenium(url: str, headless: bool) -> Optional[str]:
    driver = get_driver(headless=headless)
    try:
        driver.get(url)
        time.sleep(1.2)  # allow ads & menu JS to settle, as content is rendered server-side
        return driver.page_source
    finally:
        driver.quit()


# parsing functions

# normalize text extraction
def to_plain_text(el) -> str:
    # remove whitespace & non-breaking spaces
    return re.sub(r"\s+", " ", (el.get_text(separator=" ", strip=True) if el else "")).replace("\xa0", " ").strip()

# parse "games behind" which may have half-games
def parse_half_game(gb_text: str) -> Optional[float]:
    if gb_text is None:
        return None
    s = str(gb_text).strip()
    if s in ("--", "—", "–", "0", "0.0"):
        return 0.0
    # Convert half symbol
    s = s.replace("½", ".5")
    # Some rows show "0" for leaders
    s = s if s else "0"
    try:
        return float(s)
    except ValueError:
        # Sometimes "16½" after cleanup, 16.5 works; anything else -> None
        m = re.search(r"(\d+(\.\d+)?)", s)
        return float(m.group(1)) if m else None

# parse payroll string
def parse_payroll(text: str) -> str:
    """
    Keep the raw payroll string exactly as shown on the site (e.g., "$11,970,412" or "--").
    We'll normalize to millions later in import_db.py.
    """
    s = (text or "").strip()
    # Normalize em/en dashes to --
    if s in {"—", "–"}:
        return "--"
    return s


# locate the correct standings table
def find_standings_table(soup: BeautifulSoup, league: str, year: int):
    """
    The page has multiple 'ba-table' sections. The one we need has an <h2> like:
      '1985 National League Team Standings' OR '1985 American League Team Standings'
    We locate that header text and then take the nearest <table>.
    """
    league_name = "National" if league == "NL" else "American"
    target = f"{year} {league_name} League Team Standings"
    # look for any h2 containing that exact phrase, since it's inside the table we 
    for h2 in soup.find_all("h2"):
        if target.lower() in to_plain_text(h2).lower():
            # the <h2> sits inside a table header cell; get the nearest ancestor <table>
            table = h2.find_parent("table")
            if table:
                return table
    # fallback, first table that has a 'Payroll' header and a banner cell for divisions
    for table in soup.find_all("table"):
        header_text = to_plain_text(table)
        if "Team Standings" in header_text and "Payroll" in header_text:
            return table
    return None


# parse the standings table into structured rows
def parse_standings_table(table, year: int, league: str) -> List[Dict]:
    """
    Parses the exact structure shown in the HTML you pasted.
    Division is denoted by a <td class="banner middle">East/West/Central with rowspan.
    Team rows look like:
      <tr>
        <td class="datacolBox"><a ...>Los Angeles Dodgers</a></td>
        <td class="datacolBoxC">95</td>
        <td class="datacolBoxC">67</td>
        <td class="datacolBlue">.586</td>
        <td class="datacolBoxC">0</td>
        <td class="datacolBoxC">$11,970,412</td>
      </tr>
    """
    rows: List[Dict] = []
    current_div: Optional[str] = None

    # iterate over table rows
    for tr in table.find_all("tr"):
        tds = tr.find_all("td")
        if not tds:
            continue

        # check for banner row indicating division
        first_classes = " ".join(tds[0].get("class", []))
        if "banner" in first_classes and ("East" in tr.get_text() or "West" in tr.get_text() or "Central" in tr.get_text()):
            # find the exact division word in the row
            txt = to_plain_text(tr)
            if "East" in txt:
                current_div = "East"
            elif "West" in txt:
                current_div = "West"
            elif "Central" in txt:
                current_div = "Central"
            continue

        # skip header rows, cells labeled 'Team | Roster', 'W', 'L', 'WP', 'GB', 'Payroll', and league banners
        joined = " ".join(to_plain_text(td) for td in tds)
        if ("Team | Roster" in joined and "Payroll" in joined) or joined.strip() in {"N.L.", "A.L."}:
            continue

        # team rows have 6 data cells WHEN there is no leading division cell in that row
        # or 7 cells when the division banner is included on the same row (rowspan start).
        # detect by presence of a team link in one of the cells.
        team_cell = None
        for td in tds:
            if td.find("a") and "/teamstats/roster.php" in str(td):
                team_cell = td
                break
        if not team_cell:
            continue  # if not a team row

        # determine the team name and stats
        cells_text = [to_plain_text(td) for td in tds]
        team_name = to_plain_text(team_cell)

        # build a list of only the stat cells: W, L, WP, GB, Payroll
        # find team cell index, read the next 5 textual cells after it
        idx = tds.index(team_cell)
        needed = []
        for td in tds[idx + 1 : idx + 6]:
            needed.append(to_plain_text(td))
        if len(needed) < 5:
            # sometimes the div banner occupies col0; in those cases, the team + 5 may still exist.  Skip if not enough.
            continue

        wins_txt, losses_txt, wp_txt, gb_txt, payroll_txt = needed

        # coerce wins/losses to int; if that fails, skip
        try:
            wins = int(wins_txt.replace(",", ""))
            losses = int(losses_txt.replace(",", ""))
        except ValueError:
            continue

        # winning percentage, normalize commas to dot and coerce
        wp_num: Optional[float] = None
        if wp_txt:
            wp_num = None
            s = wp_txt.replace(",", ".")
            m = re.search(r"(\d*\.\d+|\d+)", s)
            if m:
                try:
                    wp_num = float(m.group(1))
                except ValueError:
                    wp_num = None

        # parse games behind
        gb_num = parse_half_game(gb_txt)
        payroll_raw = parse_payroll(payroll_txt)

        # append the structured row
        rows.append({
            "year": year,
            "league": league,
            "division": current_div,   # carried from the banner rows above
            "team": team_name,
            "wins": wins,
            "losses": losses,
            "wp": wp_num if wp_num is not None else None,
            "gb": gb_txt,              # keep original for CSV (e.g., 16½)
            "payroll": payroll_raw,    # keep as-is ($11,970,412 or --)
        })

    return rows

# main scraping logic
def scrape_one_page(html: str, year: int, league: str) -> List[Dict]:
    soup = BeautifulSoup(html, "html.parser")
    table = find_standings_table(soup, league, year)
    if not table:
        return []
    return parse_standings_table(table, year, league)

# scrape for one year across both leagues
def scrape_year(year: int, engine: str, headful: bool) -> List[Dict]:
    out: List[Dict] = []
    for league in ("AL", "NL"):
        u = url_for(year, league)
        print(f"[{year} {league}] {u}")
        
        # fetch page
        html = None
        if engine == "requests":
            html = fetch_requests(u)
            if html is None:
                # Fallback to selenium if available
                if HAVE_SELENIUM:
                    html = fetch_selenium(u, headless=not headful)
        else:
            # engine == "selenium"
            if not HAVE_SELENIUM:
                raise RuntimeError("Selenium engine requested but selenium not installed.")
            html = fetch_selenium(u, headless=not headful)
            # Fallback to requests
            if html is None:
                html = fetch_requests(u)

        if not html:
            print(f"[{year} {league}] ERROR: could not fetch page.")
            continue
        
        # parse page
        rows = scrape_one_page(html, year, league)
        if not rows:
            save_debug_html(year, league, html, "no_rows")
            print(f"[{year} {league}] Parsed 0 rows — saved HTML.")
        else:
            print(f"[{year} {league}] Parsed {len(rows)} rows.")
            out.extend(rows)
            # debug sample for future reference
            save_debug_html(year, league, html, "parsed_ok")

        # pacing to avoid tripping ad/CDN weirdness
        time.sleep(0.7 + random.random() * 0.6)

    return out

# write out to CSV
def write_csv(path: Path, rows: List[Dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = ["year","league","division","team","wins","losses","wp","gb","payroll"]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"Saved {len(rows)} rows -> {path}")
    
# main entry point
def main():
    ap = argparse.ArgumentParser(description="Scrape MLB standings from Baseball Almanac into CSV (robust parser).")
    ap.add_argument("--start", type=int, default=1985, help="Start year (inclusive)")
    ap.add_argument("--end", type=int, default=2010, help="End year (inclusive)")
    ap.add_argument("--engine", choices=["requests", "selenium"], default="requests",
                    help="Primary fetch engine. Falls back to the other when possible.")
    ap.add_argument("--headful", action="store_true", help="Show browser window if using selenium")
    args = ap.parse_args()
    
    # scrape across years
    all_rows: List[Dict] = []
    for year in range(args.start, args.end + 1):
        yr_rows = scrape_year(year, engine=args.engine, headful=args.headful)
        all_rows.extend(yr_rows)
    # final output
    if not all_rows:
        print("\nNo rows parsed across all years — open files under debug/ to see what the site served.")
    write_csv(Path("data/standings.csv"), all_rows)

if __name__ == "__main__":
    main()
