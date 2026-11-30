"""Scheduled collection and analysis of OSM tag keys for Kazakhstan."""

import logging
import sys
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow import DAG
from airflow.exceptions import AirflowFailException
from airflow.operators.python import PythonOperator

PROJECT = Path(__file__).resolve().parents[1]
DATA = PROJECT / "data"
RAW = DATA / "raw_data.csv"
CLEANED = DATA / "cleaned_data.csv"
MIN_RECORDS = 200
logger = logging.getLogger(__name__)

# The existing scripts import sibling modules by name.
sys.path.insert(0, str(PROJECT / "src"))


def scrape():
    from scraper import RobotsDisallowedError, scrape_keys

    try:
        output = scrape_keys(output_path=RAW, headless=True, timeout=60,
                             max_records=500, min_records=MIN_RECORDS)
    except RobotsDisallowedError as exc:
        raise AirflowFailException(str(exc)) from exc

    logger.info("Scraping completed. CSV written to %s", output)


def clean():
    from cleaner import clean_data

    output = clean_data(input_path=RAW, output_path=CLEANED,
                        report_path=DATA / "quality_report.json",
                        rejected_path=DATA / "rejected_rows.csv",
                        min_records=MIN_RECORDS)
    logger.info("Cleaning completed. CSV written to %s", output)


def validate():
    from validator import validate_cleaned_csv

    metrics = validate_cleaned_csv(CLEANED, min_records=MIN_RECORDS)
    logger.info("Quality checks passed for %d records", metrics["records"])


def load():
    import sqlite3
    from contextlib import closing

    from loader import DB_FILE, load_database

    load_database()
    with closing(sqlite3.connect(f"{DB_FILE.as_uri()}?mode=ro", uri=True)) as connection:
        count, unique = connection.execute(
            "SELECT COUNT(*), COUNT(DISTINCT tag_key) FROM osm_tags"
        ).fetchone()
    if count < MIN_RECORDS or unique != count:
        raise ValueError(f"Unexpected SQLite row counts: {count} rows, {unique} keys")
    logger.info("SQLite snapshot at %s contains %d rows and %d unique keys", DB_FILE, count, unique)


def analyze():
    from analysis import RESULTS_DIR, run_analysis
    from visualization import create_visualizations

    run_analysis()
    create_visualizations()
    logger.info("SQL results and figures written to %s", RESULTS_DIR)


with DAG(
    dag_id="taginfo_kazakhstan",
    description="Collect Taginfo Kazakhstan keys, validate and analyze a SQLite snapshot",
    start_date=pendulum.datetime(2026, 11, 29, tz="UTC"),
    schedule="@daily",
    catchup=False,
    max_active_runs=1,
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=10),
        "execution_timeout": timedelta(minutes=20),
    },
    tags=["taginfo", "openstreetmap"],
) as dag:
    scrape_data = PythonOperator(task_id="scrape_data", python_callable=scrape)
    clean_data = PythonOperator(task_id="clean_data", python_callable=clean)
    validate_data = PythonOperator(task_id="validate_data", python_callable=validate)
    load_to_sqlite = PythonOperator(task_id="load_to_sqlite", python_callable=load)
    analyze_data = PythonOperator(task_id="analyze_data", python_callable=analyze)

    scrape_data >> clean_data >> validate_data >> load_to_sqlite >> analyze_data
