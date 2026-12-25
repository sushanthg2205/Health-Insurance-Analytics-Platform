
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
BRONZE_DIR = PROJECT_ROOT / "data" / "bronze"
DB_PATH = BRONZE_DIR / "health_insurance.duckdb"
AUDIT_PATH = BRONZE_DIR / "ingestion_audit.json"

DATASETS = [
    "members",
    "policies",
    "providers",
    "claims",
    "claim_line_items",
    "payments",
    "authorizations",
]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("bronze_ingestion")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_audit() -> list[dict]:
    if not AUDIT_PATH.exists():
        return []

    try:
        return json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        logger.warning("Existing audit file could not be read.")
        return []


def save_audit(records: list[dict]) -> None:
    AUDIT_PATH.write_text(
        json.dumps(records, indent=4),
        encoding="utf-8",
    )


def ingest_dataset(
    connection: duckdb.DuckDBPyConnection,
    dataset_name: str,
    batch_id: str,
) -> dict:
    source_file = RAW_DIR / f"{dataset_name}.csv"

    if not source_file.exists():
        raise FileNotFoundError(
            f"Source dataset not found: {source_file}"
        )

    logger.info("Reading %s", source_file.name)

    dataframe = pd.read_csv(source_file)

    if dataframe.empty:
        raise ValueError(f"{dataset_name} contains no records.")

    dataframe["_ingested_at"] = utc_now()
    dataframe["_source_file"] = source_file.name
    dataframe["_batch_id"] = batch_id

    table_name = f"bronze_{dataset_name}"

    connection.register("incoming_dataframe", dataframe)

    try:
        # Replace only this dataset's Bronze table.
        connection.execute(
            f"""
            CREATE OR REPLACE TABLE {table_name} AS
            SELECT * FROM incoming_dataframe
            """
        )
    finally:
        connection.unregister("incoming_dataframe")

    stored_count = connection.execute(
        f"SELECT COUNT(*) FROM {table_name}"
    ).fetchone()[0]

    if stored_count != len(dataframe):
        raise RuntimeError(
            f"Row count mismatch for {dataset_name}: "
            f"expected {len(dataframe)}, found {stored_count}"
        )

    result = {
        "dataset": dataset_name,
        "table_name": table_name,
        "source_file": source_file.name,
        "rows_read": len(dataframe),
        "rows_loaded": stored_count,
        "status": "SUCCESS",
        "batch_id": batch_id,
        "ingested_at": utc_now(),
    }

    logger.info(
        "SUCCESS | %s | %s rows",
        table_name,
        stored_count,
    )

    return result


def main() -> None:
    BRONZE_DIR.mkdir(parents=True, exist_ok=True)

    batch_id = str(uuid.uuid4())

    print("=" * 65)
    print("HEALTH INSURANCE BRONZE INGESTION")
    print("=" * 65)
    print(f"Database : {DB_PATH}")
    print(f"Batch ID : {batch_id}")
    print()

    audit_records = load_audit()
    batch_results = []

    connection = duckdb.connect(str(DB_PATH))

    try:
        connection.execute("CREATE SCHEMA IF NOT EXISTS bronze")

        # Use one transaction for the entire batch.
        connection.execute("BEGIN TRANSACTION")

        try:
            for dataset in DATASETS:
                result = ingest_dataset(
                    connection,
                    dataset,
                    batch_id,
                )
                batch_results.append(result)

            connection.execute("COMMIT")

        except Exception:
            connection.execute("ROLLBACK")
            raise

    except Exception:
        logger.exception("Bronze ingestion failed.")
        raise

    finally:
        connection.close()

    total_rows = sum(
        item["rows_loaded"] for item in batch_results
    )

    batch_summary = {
        "batch_id": batch_id,
        "started_at": batch_results[0]["ingested_at"],
        "completed_at": utc_now(),
        "status": "SUCCESS",
        "datasets_processed": len(batch_results),
        "total_rows_loaded": total_rows,
        "results": batch_results,
    }

    audit_records.append(batch_summary)
    save_audit(audit_records)

    print()
    print("=" * 65)
    print("BRONZE INGESTION SUMMARY")
    print("=" * 65)

    for item in batch_results:
        print(
            f"{item['table_name']:<30} "
            f"{item['rows_loaded']:>10,} rows | "
            f"{item['status']}"
        )

    print("-" * 65)
    print(f"Datasets loaded : {len(batch_results)}")
    print(f"Total rows      : {total_rows:,}")
    print("Status          : SUCCESS")
    print(f"Audit report    : {AUDIT_PATH}")
    print("=" * 65)


if __name__ == "__main__":
    main()
