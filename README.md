![Dashboard Screenshot](screenshot.png)

##Summary
This project scrapes, cleans, and visualizes historical MLB team standings data from Baseball-Almanac. I chose to compare wins and payrolls the most, and feature several visualizations that indicate trends! We find payrolls generally increase odds of winning, and winning teams seem to win substantially more games than the other teams contending in a given season.
This project represents my best effort within the available time and resources. While there are known limitations and areas for improvement, the core objectives are met and the work reflects a genuine attempt to apply the required concepts as effectively as possible.

##Setup steps

1. Open the project folder
type "cd mlb-history-capstone"

2. Create and activate a virtual environment

    - Mac/Linux:
    - python -m venv .venv && source .venv/bin/activate

    - Windows:
    - python -m venv .venv && .venv\Scripts\activate

3. Install the required dependencies
    pip install -r requirements.txt

4. Import and clean the data into the SQLite database
    python import_db.py

5. Run the scraper to download HTML pages
    python scraper.py --start 1985 --end 2003 --browser firefox

6. Run example command-line queries
    python query_tool.py show-year --year 1998 --league NL

7. Launch the Streamlit dashboard
    streamlit run dashboard.py
    Then open the link shown in your terminal, which should be http://localhost:8501