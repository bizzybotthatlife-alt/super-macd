"""
WEEKLY BLACK CINEMA MOVIE BOT
Pulls trending action/drama movies from TMDB, filters them down to
Black-led / Black-themed films using a local reference list
(black_creators.json), and writes the top 10 by popularity to
top10.json for the dashboard (dashboard.html) to display.

Run manually:
    TMDB_API_KEY=your_key_here python3 movie_bot.py

Run weekly via cron (every Monday at 6am):
    0 6 * * 1 cd /path/to/super-macd && TMDB_API_KEY=your_key_here /usr/bin/python3 movie_bot.py >> movie_bot_cron.log 2>&1

Requires: pip install requests
"""

import json
import logging
import os
import sys
import time

import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REFERENCE_FILE = os.path.join(BASE_DIR, "black_creators.json")
OUTPUT_FILE = os.path.join(BASE_DIR, "top10.json")
LOG_FILE = os.path.join(BASE_DIR, "movie_bot.log")

TMDB_BASE_URL = "https://api.themoviedb.org/3"
GENRE_IDS = "28,18"  # Action, Drama
DISCOVER_PAGES = 3  # 20 results/page -> up to 60, trimmed to 50
TOP_BILLED_COUNT = 10
REQUEST_TIMEOUT = 10
REQUEST_DELAY = 0.25  # be polite between per-movie credits calls

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("movie_bot")


def get_api_key():
    api_key = os.getenv("TMDB_API_KEY")
    if not api_key:
        log.error("TMDB_API_KEY environment variable is not set.")
        raise SystemExit(1)
    return api_key


def discover_movies(api_key, pages=DISCOVER_PAGES):
    """Pull popular action/drama movies from TMDB, deduped by id."""
    movies = {}
    for page in range(1, pages + 1):
        params = {
            "api_key": api_key,
            "with_genres": GENRE_IDS,
            "sort_by": "popularity.desc",
            "region": "US",
            "language": "en-US",
            "page": page,
        }
        try:
            resp = requests.get(f"{TMDB_BASE_URL}/discover/movie", params=params, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
        except requests.RequestException as e:
            log.error(f"discover/movie failed on page {page}: {e}")
            continue
        for movie in resp.json().get("results", []):
            movies[movie["id"]] = movie
        time.sleep(REQUEST_DELAY)
    return list(movies.values())[:50]


def get_credits(api_key, movie_id):
    """Return (top-billed cast names, director name) for one movie."""
    params = {"api_key": api_key}
    try:
        resp = requests.get(f"{TMDB_BASE_URL}/movie/{movie_id}/credits", params=params, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
    except requests.RequestException as e:
        log.warning(f"credits fetch failed for movie {movie_id}: {e}")
        return [], None
    data = resp.json()
    cast_names = [c["name"] for c in data.get("cast", [])[:TOP_BILLED_COUNT]]
    director = next((c["name"] for c in data.get("crew", []) if c.get("job") == "Director"), None)
    return cast_names, director


def load_reference_names():
    """Load the black_creators.json reference list as a lowercased name set."""
    try:
        with open(REFERENCE_FILE, "r") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        log.error(f"Failed to load reference list {REFERENCE_FILE}: {e}")
        raise SystemExit(1)
    names = set()
    for key in ("actors", "directors", "production_companies"):
        for name in data.get(key, []):
            names.add(name.strip().lower())
    return names


def matches_reference(cast_names, director, reference_names):
    if director and director.strip().lower() in reference_names:
        return True
    return any(name.strip().lower() in reference_names for name in cast_names)


def build_top10(api_key):
    reference_names = load_reference_names()
    movies = discover_movies(api_key)
    log.info(f"Pulled {len(movies)} movies from TMDB discover/movie.")

    matched = []
    for movie in movies:
        cast_names, director = get_credits(api_key, movie["id"])
        time.sleep(REQUEST_DELAY)
        if matches_reference(cast_names, director, reference_names):
            matched.append(movie)

    log.info(f"{len(matched)} of {len(movies)} movies matched the Black creators reference list.")

    matched.sort(key=lambda m: m.get("popularity", 0), reverse=True)
    top10 = matched[:10]

    results = [
        {
            "title": m.get("title"),
            "poster_path": m.get("poster_path"),
            "release_date": m.get("release_date"),
            "overview": m.get("overview"),
            "popularity": m.get("popularity"),
        }
        for m in top10
    ]
    return results


def write_output(results):
    tmp = OUTPUT_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"generated_at": time.time(), "movies": results}, f, indent=2)
    os.replace(tmp, OUTPUT_FILE)
    log.info(f"Wrote {len(results)} movies to {OUTPUT_FILE}")


def run():
    log.info("movie_bot run starting")
    api_key = get_api_key()
    try:
        results = build_top10(api_key)
    except Exception as e:
        log.error(f"movie_bot run failed: {e}")
        raise SystemExit(1)
    write_output(results)
    log.info("movie_bot run complete")


if __name__ == "__main__":
    run()
