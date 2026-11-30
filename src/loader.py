
import csv
import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

CSV_FILE = PROJECT_ROOT / "data" / "cleaned_data.csv"
DB_FILE = PROJECT_ROOT / "data" / "output.db"
SCHEMA_FILE = PROJECT_ROOT / "src" / "schema.sql"

MIN_RECORDS = 200

COLUMNS = [
    "tag_key",
    "count_all",
    "count_nodes",
    "count_ways",
    "count_relations",
    "unique_values",
    "in_wiki",
    "scraped_at"
]

INTEGER_COLUMNS = [
    "count_all",
    "count_nodes",
    "count_ways",
    "count_relations",
    "unique_values"
]


def read_csv():
    records = []

    with open(CSV_FILE, "r", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)

        if reader.fieldnames != COLUMNS:
            raise ValueError("CSV columns do not match the data contract")

        for row in reader:
            record = {}

            for column in COLUMNS:
                record[column] = row[column]

            for column in INTEGER_COLUMNS:
                record[column] = int(record[column])

                if record[column] < 0:
                    raise ValueError(
                        f"Negative value in {column}"
                    )

            if record["in_wiki"] == "":
                record["in_wiki"] = None
            else:
                record["in_wiki"] = int(record["in_wiki"])

            if record["in_wiki"] not in (0, 1, None):
                raise ValueError("Invalid in_wiki value")

            if not record["tag_key"]:
                raise ValueError("Empty tag_key")

            if record["count_all"] != (
                record["count_nodes"]
                + record["count_ways"]
                + record["count_relations"]
            ):
                raise ValueError(
                    f"Inconsistent counts: {record['tag_key']}"
                )

            records.append(record)

    keys = [row["tag_key"] for row in records]

    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate tag_key values found")

    if len(records) < MIN_RECORDS:
        raise ValueError(
            f"Only {len(records)} valid records. "
            f"Minimum required: {MIN_RECORDS}"
        )

    return records


def load_database():
    records = read_csv()

    DB_FILE.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DB_FILE)

    try:
        schema = SCHEMA_FILE.read_text(encoding="utf-8")
        connection.executescript(schema)

        connection.execute("BEGIN IMMEDIATE")

        connection.execute("DELETE FROM osm_tags")

        insert_query = """
            INSERT INTO osm_tags (
                tag_key,
                count_all,
                count_nodes,
                count_ways,
                count_relations,
                unique_values,
                in_wiki,
                scraped_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """

        values = [
            tuple(record[column] for column in COLUMNS)
            for record in records
        ]

        connection.executemany(insert_query, values)
        connection.commit()

        print("Database loaded successfully!")
        print(f"Records inserted: {len(records)}")
        print(f"Database: {DB_FILE}")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    load_database()
