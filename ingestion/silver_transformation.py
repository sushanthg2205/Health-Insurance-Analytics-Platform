
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "data" / "bronze" / "health_insurance.duckdb"
SILVER_DIR = PROJECT_ROOT / "data" / "silver"
AUDIT_PATH = SILVER_DIR / "silver_transformation_audit.json"

DATASETS = {
    "members": {
        "pk": "member_id",
        "required": [
            "member_id", "first_name", "last_name",
            "date_of_birth", "gender", "state",
        ],
        "dates": ["date_of_birth", "member_since"],
        "numbers": [],
    },
    "policies": {
        "pk": "policy_id",
        "required": [
            "policy_id", "member_id", "policy_type",
            "sum_insured", "annual_premium",
            "effective_date", "expiry_date",
        ],
        "dates": ["effective_date", "expiry_date"],
        "numbers": [
            "sum_insured", "annual_premium",
            "deductible", "co_payment_pct",
        ],
    },
    "providers": {
        "pk": "provider_id",
        "required": [
            "provider_id", "provider_name",
            "provider_type", "state",
        ],
        "dates": [],
        "numbers": [],
    },
    "claims": {
        "pk": "claim_id",
        "required": [
            "claim_id", "policy_id", "member_id",
            "provider_id", "claim_date",
            "claim_amount", "approved_amount", "claim_status",
        ],
        "dates": ["claim_date", "processed_date"],
        "numbers": ["claim_amount", "approved_amount"],
    },
    "claim_line_items": {
        "pk": "claim_line_id",
        "required": [
            "claim_line_id", "claim_id",
            "service_name", "line_amount",
        ],
        "dates": [],
        "numbers": ["quantity", "unit_amount", "line_amount"],
    },
    "payments": {
        "pk": "payment_id",
        "required": [
            "payment_id", "claim_id",
            "payment_amount", "payment_status",
        ],
        "dates": ["payment_date"],
        "numbers": ["payment_amount"],
    },
    "authorizations": {
        "pk": "authorization_id",
        "required": [
            "authorization_id", "policy_id", "member_id",
            "provider_id", "requested_amount",
            "authorization_status",
        ],
        "dates": ["request_date", "decision_date"],
        "numbers": ["requested_amount", "approved_amount"],
    },
}

# Each relationship is checked against previously cleaned Silver data.
FOREIGN_KEYS = {
    "policies": {
        "member_id": ("members", "member_id"),
    },
    "claims": {
        "policy_id": ("policies", "policy_id"),
        "member_id": ("members", "member_id"),
        "provider_id": ("providers", "provider_id"),
    },
    "claim_line_items": {
        "claim_id": ("claims", "claim_id"),
    },
    "payments": {
        "claim_id": ("claims", "claim_id"),
    },
    "authorizations": {
        "policy_id": ("policies", "policy_id"),
        "member_id": ("members", "member_id"),
        "provider_id": ("providers", "provider_id"),
    },
}

PROCESS_ORDER = list(DATASETS)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("silver_transformation")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def cast_types(
    dataframe: pd.DataFrame,
    config: dict,
) -> pd.DataFrame:
    """Standardize date and numeric columns."""
    dataframe = dataframe.copy()

    for column in config["dates"]:
        if column in dataframe.columns:
            dataframe[column] = pd.to_datetime(
                dataframe[column],
                errors="coerce",
            ).dt.date

    for column in config["numbers"]:
        if column in dataframe.columns:
            dataframe[column] = pd.to_numeric(
                dataframe[column],
                errors="coerce",
            )

    return dataframe


def validate_dataset(
    dataset: str,
    dataframe: pd.DataFrame,
    clean_data: dict[str, pd.DataFrame],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Separate valid records from quarantined records."""

    config = DATASETS[dataset]
    pk = config["pk"]
    dataframe = cast_types(dataframe, config)

    reasons = pd.Series("", index=dataframe.index, dtype="object")

    def add_reason(mask: pd.Series, message: str) -> None:
        nonlocal reasons
        reasons.loc[mask] = reasons.loc[mask].apply(
            lambda old: f"{old}; {message}" if old else message
        )

    # Required fields
    for column in config["required"]:
        if column not in dataframe.columns:
            raise ValueError(
                f"{dataset}: missing required column {column}"
            )

        mask = (
            dataframe[column].isna()
            | dataframe[column].astype(str).str.strip().eq("")
        )
        add_reason(mask, f"missing required field: {column}")

    # Primary key uniqueness
    duplicate_mask = dataframe[pk].duplicated(keep="first")
    add_reason(duplicate_mask, f"duplicate primary key: {pk}")

    # Date conversion failures
    for column in config["dates"]:
        if column in config["required"]:
            mask = dataframe[column].isna()
            add_reason(mask, f"invalid date: {column}")

    # Numeric conversion and business rules
    positive_columns = {
        "sum_insured", "annual_premium", "claim_amount",
        "line_amount", "payment_amount", "requested_amount",
    }

    nonnegative_columns = {
        "approved_amount", "deductible", "co_payment_pct",
        "quantity", "unit_amount",
    }

    for column in config["numbers"]:
        if column not in dataframe.columns:
            continue

        add_reason(
            dataframe[column].isna(),
            f"invalid numeric value: {column}",
        )

        if column in positive_columns:
            add_reason(
                dataframe[column].notna()
                & (dataframe[column] <= 0),
                f"{column} must be positive",
            )

        if column in nonnegative_columns:
            add_reason(
                dataframe[column].notna()
                & (dataframe[column] < 0),
                f"{column} cannot be negative",
            )

    # Foreign key checks
    for column, (parent_dataset, parent_key) in (
        FOREIGN_KEYS.get(dataset, {}).items()
    ):
        parent = clean_data[parent_dataset]
        valid_values = set(parent[parent_key].dropna().tolist())

        mask = (
            dataframe[column].notna()
            & ~dataframe[column].isin(valid_values)
        )
        add_reason(
            mask,
            f"unknown {parent_dataset} reference in {column}",
        )

    # Cross-field consistency
    if dataset == "claims":
        policy_members = (
            clean_data["policies"]
            .set_index("policy_id")["member_id"]
            .to_dict()
        )
        expected_members = dataframe["policy_id"].map(policy_members)

        add_reason(
            expected_members.notna()
            & (dataframe["member_id"] != expected_members),
            "claim member does not match policy member",
        )

        add_reason(
            dataframe["approved_amount"].notna()
            & dataframe["claim_amount"].notna()
            & (
                dataframe["approved_amount"]
                > dataframe["claim_amount"]
            ),
            "approved amount exceeds claim amount",
        )

    if dataset == "authorizations":
        policy_members = (
            clean_data["policies"]
            .set_index("policy_id")["member_id"]
            .to_dict()
        )
        expected_members = dataframe["policy_id"].map(policy_members)

        add_reason(
            expected_members.notna()
            & (dataframe["member_id"] != expected_members),
            "authorization member does not match policy member",
        )

        if "approved_amount" in dataframe.columns:
            add_reason(
                dataframe["approved_amount"].notna()
                & dataframe["requested_amount"].notna()
                & (
                    dataframe["approved_amount"]
                    > dataframe["requested_amount"]
                ),
                "authorization approval exceeds requested amount",
            )

    # Policy date consistency
    if dataset == "policies":
        add_reason(
            dataframe["effective_date"].notna()
            & dataframe["expiry_date"].notna()
            & (
                dataframe["effective_date"]
                >= dataframe["expiry_date"]
            ),
            "policy effective date must precede expiry date",
        )

    # Build valid and quarantine outputs
    valid_mask = reasons.eq("")

    valid = dataframe.loc[valid_mask].copy()
    quarantine = dataframe.loc[~valid_mask].copy()

    if not quarantine.empty:
        quarantine["_quarantine_reason"] = reasons.loc[
            ~valid_mask
        ]
        quarantine["_quarantined_at"] = utc_now()

    valid["_silver_processed_at"] = utc_now()

    return valid, quarantine


def write_table(
    connection: duckdb.DuckDBPyConnection,
    table_name: str,
    dataframe: pd.DataFrame,
) -> None:
    """Write a DataFrame to a Silver table."""
    connection.register("silver_input", dataframe)

    try:
        connection.execute(
            f"""
            CREATE OR REPLACE TABLE silver.{table_name} AS
            SELECT * FROM silver_input
            """
        )
    finally:
        connection.unregister("silver_input")


def main() -> None:
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Bronze database not found: {DB_PATH}"
        )

    SILVER_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 68)
    print("HEALTH INSURANCE SILVER TRANSFORMATION")
    print("=" * 68)

    connection = duckdb.connect(str(DB_PATH))
    clean_data: dict[str, pd.DataFrame] = {}
    results = []

    try:
        connection.execute("CREATE SCHEMA IF NOT EXISTS silver")
        connection.execute("BEGIN TRANSACTION")

        try:
            for dataset in PROCESS_ORDER:
                bronze_table = f"bronze_{dataset}"

                dataframe = connection.execute(
                    f"SELECT * FROM main.{bronze_table}"
                ).fetchdf()

                valid, quarantine = validate_dataset(
                    dataset,
                    dataframe,
                    clean_data,
                )

                silver_table = dataset
                quarantine_table = f"quarantine_{dataset}"

                write_table(
                    connection,
                    silver_table,
                    valid,
                )

                write_table(
                    connection,
                    quarantine_table,
                    quarantine,
                )

                clean_data[dataset] = valid

                result = {
                    "dataset": dataset,
                    "bronze_rows": len(dataframe),
                    "silver_rows": len(valid),
                    "quarantined_rows": len(quarantine),
                    "status": "SUCCESS",
                }
                results.append(result)

                logger.info(
                    "%s | Bronze: %s | Silver: %s | Quarantine: %s",
                    dataset,
                    len(dataframe),
                    len(valid),
                    len(quarantine),
                )

            connection.execute("COMMIT")

        except Exception:
            connection.execute("ROLLBACK")
            raise

    except Exception:
        logger.exception("Silver transformation failed.")
        raise

    finally:
        connection.close()

    summary = {
        "completed_at": utc_now(),
        "status": "SUCCESS",
        "datasets_processed": len(results),
        "total_bronze_rows": sum(
            item["bronze_rows"] for item in results
        ),
        "total_silver_rows": sum(
            item["silver_rows"] for item in results
        ),
        "total_quarantined_rows": sum(
            item["quarantined_rows"] for item in results
        ),
        "results": results,
    }

    AUDIT_PATH.write_text(
        json.dumps(summary, indent=4),
        encoding="utf-8",
    )

    print("\n" + "=" * 68)
    print("SILVER TRANSFORMATION SUMMARY")
    print("=" * 68)

    for item in results:
        print(
            f"{item['dataset']:<22} "
            f"Bronze: {item['bronze_rows']:>8,} | "
            f"Silver: {item['silver_rows']:>8,} | "
            f"Quarantine: {item['quarantined_rows']:>6,}"
        )

    print("-" * 68)
    print(f"Total Bronze rows     : {summary['total_bronze_rows']:,}")
    print(f"Total Silver rows     : {summary['total_silver_rows']:,}")
    print(
        f"Total quarantined rows: "
        f"{summary['total_quarantined_rows']:,}"
    )
    print("Status                : SUCCESS")
    print(f"Audit report          : {AUDIT_PATH}")
    print("=" * 68)


if __name__ == "__main__":
    main()
