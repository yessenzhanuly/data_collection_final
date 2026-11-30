import sqlite3
import csv
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DB_FILE = PROJECT_ROOT / "data" / "output.db"
RESULTS_DIR = PROJECT_ROOT / "results"

QUERIES = {
    "Top 10 OSM keys": """
        SELECT tag_key, count_all
        FROM osm_tags
        ORDER BY count_all DESC
        LIMIT 10
    """,

    "Top 10 Nodes": """
        SELECT tag_key, count_nodes
        FROM osm_tags
        ORDER BY count_nodes DESC
        LIMIT 10
    """,

    "Top 10 Ways": """
        SELECT tag_key, count_ways
        FROM osm_tags
        ORDER BY count_ways DESC
        LIMIT 10
    """,

    "Top 10 Relations": """
        SELECT tag_key, count_relations
        FROM osm_tags
        ORDER BY count_relations DESC
        LIMIT 10
    """,

    "Top 10 Unique Values": """
        SELECT tag_key, unique_values
        FROM osm_tags
        ORDER BY unique_values DESC
        LIMIT 10
    """,

    "Wiki Documentation": """
        SELECT
            COUNT(*) AS known_records,
            SUM(CASE WHEN in_wiki = 1 THEN 1 ELSE 0 END)
                AS documented,
            SUM(CASE WHEN in_wiki = 0 THEN 1 ELSE 0 END)
                AS undocumented,
            ROUND(
                100.0 * SUM(CASE WHEN in_wiki = 1 THEN 1 ELSE 0 END)
                / NULLIF(COUNT(in_wiki), 0),
                2
            ) AS percentage
        FROM osm_tags
    """,

    "Element Distribution": """
        SELECT 'Nodes' AS element,
               SUM(count_nodes) AS total_usage,
               COUNT(CASE WHEN count_nodes > 0 THEN 1 END) AS keys_used
        FROM osm_tags

        UNION ALL

        SELECT 'Ways',
               SUM(count_ways),
               COUNT(CASE WHEN count_ways > 0 THEN 1 END)
        FROM osm_tags

        UNION ALL

        SELECT 'Relations',
               SUM(count_relations),
               COUNT(CASE WHEN count_relations > 0 THEN 1 END)
        FROM osm_tags
    """
}

def run_analysis():
    RESULTS_DIR.mkdir(exist_ok=True)

    connection = sqlite3.connect(DB_FILE)

    report = []

    try:
        for title, query in QUERIES.items():

            cursor = connection.execute(query)
            columns = [item[0] for item in cursor.description]
            rows = cursor.fetchall()

            report.append("\n" + "=" * 60)
            report.append(title)
            report.append("=" * 60)

            report.append(" | ".join(columns))
            report.append("-" * 60)

            for row in rows:
                report.append(" | ".join(str(value) for value in row))
            filename = (
                title.lower()
                .replace(" ", "_")
                + ".csv"
            )

            output_file = RESULTS_DIR / filename

            with open(
                output_file,
                "w",
                encoding="utf-8",
                newline=""
            ) as file:

                writer = csv.writer(file)
                writer.writerow(columns)
                writer.writerows(rows)

        report_text = "\n".join(report)

        output_file = RESULTS_DIR / "analysis_results.txt"
        output_file.write_text(
            report_text,
            encoding="utf-8"
        )

        print(report_text)
        print("\nAnalysis completed successfully!")

    finally:
        connection.close()


if __name__ == "__main__":
    run_analysis()
