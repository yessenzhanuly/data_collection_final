import sqlite3
from pathlib import Path
import matplotlib.pyplot as plt

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DB_FILE = PROJECT_ROOT / "data" / "output.db"
RESULTS_DIR = PROJECT_ROOT / "results"


def create_visualizations():
    RESULTS_DIR.mkdir(exist_ok=True)

    connection = sqlite3.connect(DB_FILE)

    query = """
        SELECT tag_key, count_all
        FROM osm_tags
        ORDER BY count_all DESC
        LIMIT 10
    """

    data = connection.execute(query).fetchall()

    keys = [row[0] for row in data]
    counts = [row[1] for row in data]

    plt.figure(figsize=(12, 6))
    plt.barh(keys[::-1], counts[::-1])
    plt.xlabel("Number of OSM objects using the key")
    plt.ylabel("OSM Tag Keys")
    plt.title("Top 10 Most Used OSM Keys in Kazakhstan")
    plt.tight_layout()

    plt.savefig(
        RESULTS_DIR / "top_10_keys.png",
        dpi=300
    )
    plt.close()
    query = """
        SELECT SUM(count_nodes), SUM(count_ways),
               SUM(count_relations)
        FROM osm_tags
    """

    nodes, ways, relations = connection.execute(
        query
    ).fetchone()

    elements = ["Nodes", "Ways", "Relations"]
    values = [nodes, ways, relations]

    plt.figure(figsize=(9, 6))
    plt.bar(elements, values)
    plt.xlabel("OSM Element Types")
    plt.ylabel("Sum of usages across keys")
    plt.title("OSM Usage Distribution by Element Type")
    plt.tight_layout()

    plt.savefig(
        RESULTS_DIR / "element_distribution.png",
        dpi=300
    )
    plt.close()

    connection.close()

    print("Visualizations created successfully!")
    print("Saved in the results folder.")


if __name__ == "__main__":
    create_visualizations()
