
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import duckdb


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "data" / "bronze" / "health_insurance.duckdb"
GOLD_DIR = PROJECT_ROOT / "data" / "gold"
AUDIT_PATH = GOLD_DIR / "gold_transformation_audit.json"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("gold_transformation")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def execute_model(
    connection: duckdb.DuckDBPyConnection,
    name: str,
    sql: str,
) -> int:
    connection.execute(sql)

    table_name = name.split(".")[-1]

    count = connection.execute(
        f"SELECT COUNT(*) FROM gold.{table_name}"
    ).fetchone()[0]

    logger.info("%-32s %10s rows | SUCCESS", name, f"{count:,}")

    return count


def main() -> None:
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found: {DB_PATH}")

    GOLD_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 72)
    print("HEALTH INSURANCE GOLD DIMENSIONAL WAREHOUSE")
    print("=" * 72)
    print(f"Database: {DB_PATH}")
    print()

    connection = duckdb.connect(str(DB_PATH))
    results = {}

    models = [
        (
            "dim_member",
            """
            CREATE OR REPLACE TABLE gold.dim_member AS
            SELECT
                member_id,
                first_name,
                last_name,
                date_of_birth,
                gender,
                city,
                state,
                postal_code,
                member_since
            FROM silver.members
            """,
        ),
        (
            "dim_policy",
            """
            CREATE OR REPLACE TABLE gold.dim_policy AS
            SELECT
                policy_id,
                member_id,
                policy_type,
                plan_name,
                sum_insured,
                annual_premium,
                deductible,
                co_payment_pct,
                effective_date,
                expiry_date,
                policy_status
            FROM silver.policies
            """,
        ),
        (
            "dim_provider",
            """
            CREATE OR REPLACE TABLE gold.dim_provider AS
            SELECT
                provider_id,
                provider_name,
                provider_type,
                city,
                state,
                postal_code,
                network_status,
                specialty
            FROM silver.providers
            """,
        ),
    ]

    try:
        connection.execute("CREATE SCHEMA IF NOT EXISTS gold")
        connection.execute("BEGIN TRANSACTION")

        try:
            print("1. BUILDING DIMENSION TABLES")
            print("-" * 72)

            for name, sql in models:
                results[name] = execute_model(
                    connection,
                    name,
                    sql,
                )

            # Build a reusable calendar dimension from all
            # important business dates.
            results["dim_date"] = execute_model(
                connection,
                "dim_date",
                """
                CREATE OR REPLACE TABLE gold.dim_date AS
                WITH all_dates AS (
                    SELECT claim_date AS date_value
                    FROM silver.claims

                    UNION

                    SELECT processed_date
                    FROM silver.claims
                    WHERE processed_date IS NOT NULL

                    UNION

                    SELECT payment_date
                    FROM silver.payments

                    UNION

                    SELECT request_date
                    FROM silver.authorizations

                    UNION

                    SELECT decision_date
                    FROM silver.authorizations
                    WHERE decision_date IS NOT NULL

                    UNION

                    SELECT effective_date
                    FROM silver.policies

                    UNION

                    SELECT expiry_date
                    FROM silver.policies
                ),
                unique_dates AS (
                    SELECT DISTINCT date_value
                    FROM all_dates
                    WHERE date_value IS NOT NULL
                )
                SELECT
                    CAST(
                        strftime(date_value, '%Y%m%d')
                        AS INTEGER
                    ) AS date_key,
                    date_value,
                    EXTRACT(YEAR FROM date_value)::INTEGER AS year,
                    EXTRACT(QUARTER FROM date_value)::INTEGER AS quarter,
                    EXTRACT(MONTH FROM date_value)::INTEGER AS month,
                    strftime(date_value, '%B') AS month_name,
                    strftime(date_value, '%Y-%m') AS year_month,
                    EXTRACT(DAY FROM date_value)::INTEGER AS day,
                    strftime(date_value, '%A') AS day_name,
                    EXTRACT(DOW FROM date_value)::INTEGER AS day_of_week,
                    EXTRACT(WEEK FROM date_value)::INTEGER AS week_of_year
                FROM unique_dates
                """,
            )

            print("\n2. BUILDING FACT TABLES")
            print("-" * 72)

            results["fact_claims"] = execute_model(
                connection,
                "fact_claims",
                """
                CREATE OR REPLACE TABLE gold.fact_claims AS
                SELECT
                    c.claim_id,
                    c.policy_id,
                    c.member_id,
                    c.provider_id,

                    CAST(
                        strftime(c.claim_date, '%Y%m%d')
                        AS INTEGER
                    ) AS claim_date_key,

                    c.claim_date,
                    c.processed_date,
                    c.claim_type,
                    c.diagnosis,
                    c.claim_status,
                    c.submission_channel,
                    c.claim_amount,
                    c.approved_amount,

                    p.policy_type,
                    p.sum_insured,
                    p.annual_premium,
                    p.co_payment_pct,

                    pr.network_status,
                    pr.specialty AS provider_specialty

                FROM silver.claims c

                INNER JOIN gold.dim_policy p
                    ON c.policy_id = p.policy_id

                INNER JOIN gold.dim_member m
                    ON c.member_id = m.member_id

                INNER JOIN gold.dim_provider pr
                    ON c.provider_id = pr.provider_id
                """,
            )

            results["fact_payments"] = execute_model(
                connection,
                "fact_payments",
                """
                CREATE OR REPLACE TABLE gold.fact_payments AS
                SELECT
                    p.payment_id,
                    p.claim_id,
                    c.member_id,
                    c.policy_id,
                    c.provider_id,

                    CAST(
                        strftime(p.payment_date, '%Y%m%d')
                        AS INTEGER
                    ) AS payment_date_key,

                    p.payment_date,
                    p.payment_amount,
                    p.payment_method,
                    p.payment_status,
                    p.transaction_reference

                FROM silver.payments p

                INNER JOIN gold.fact_claims c
                    ON p.claim_id = c.claim_id
                """,
            )

            results["fact_authorizations"] = execute_model(
                connection,
                "fact_authorizations",
                """
                CREATE OR REPLACE TABLE gold.fact_authorizations AS
                SELECT
                    a.authorization_id,
                    a.policy_id,
                    a.member_id,
                    a.provider_id,

                    CAST(
                        strftime(a.request_date, '%Y%m%d')
                        AS INTEGER
                    ) AS request_date_key,

                    a.request_date,
                    a.decision_date,
                    a.requested_amount,
                    a.approved_amount,
                    a.authorization_status,
                    a.treatment_type,

                    p.policy_type,
                    pr.network_status,
                    pr.specialty AS provider_specialty

                FROM silver.authorizations a

                INNER JOIN gold.dim_policy p
                    ON a.policy_id = p.policy_id

                INNER JOIN gold.dim_member m
                    ON a.member_id = m.member_id

                INNER JOIN gold.dim_provider pr
                    ON a.provider_id = pr.provider_id
                """,
            )

            results["fact_claim_line_items"] = execute_model(
                connection,
                "fact_claim_line_items",
                """
                CREATE OR REPLACE TABLE gold.fact_claim_line_items AS
                SELECT
                    li.claim_line_id,
                    li.claim_id,
                    c.member_id,
                    c.policy_id,
                    c.provider_id,

                    CAST(
                        strftime(c.claim_date, '%Y%m%d')
                        AS INTEGER
                    ) AS claim_date_key,

                    c.claim_date,
                    li.service_name,
                    li.diagnosis,
                    li.quantity,
                    li.unit_amount,
                    li.line_amount

                FROM silver.claim_line_items li

                INNER JOIN gold.fact_claims c
                    ON li.claim_id = c.claim_id
                """,
            )

            print("\n3. BUILDING BUSINESS ANALYTICS TABLES")
            print("-" * 72)

            results["executive_kpis"] = execute_model(
                connection,
                "executive_kpis",
                """
                CREATE OR REPLACE TABLE gold.executive_kpis AS
                WITH claim_metrics AS (
                    SELECT
                        COUNT(*) AS total_claims,
                        SUM(claim_amount) AS total_claim_amount,
                        SUM(approved_amount) AS total_approved_amount,

                        COUNT(*) FILTER (
                            WHERE claim_status IN (
                                'PAID', 'APPROVED', 'PARTIALLY_PAID'
                            )
                        ) AS approved_claims,

                        COUNT(*) FILTER (
                            WHERE claim_status = 'REJECTED'
                        ) AS rejected_claims,

                        COUNT(*) FILTER (
                            WHERE claim_status IN (
                                'SUBMITTED', 'UNDER_REVIEW'
                            )
                        ) AS pending_claims,

                        COUNT(*) FILTER (
                            WHERE claim_status IN (
                                'PAID', 'PARTIALLY_PAID'
                            )
                        ) AS paid_claims

                    FROM gold.fact_claims
                ),
                policy_metrics AS (
                    SELECT
                        COUNT(*) AS total_policies,
                        COUNT(*) FILTER (
                            WHERE policy_status = 'ACTIVE'
                        ) AS active_policies,
                        SUM(annual_premium) AS total_annual_premium,
                        SUM(sum_insured) AS total_sum_insured
                    FROM gold.dim_policy
                ),
                payment_metrics AS (
                    SELECT
                        COUNT(*) AS total_payment_transactions,
                        COALESCE(SUM(payment_amount), 0)
                            AS total_payments
                    FROM gold.fact_payments
                    WHERE payment_status = 'SUCCESS'
                ),
                member_metrics AS (
                    SELECT COUNT(*) AS total_members
                    FROM gold.dim_member
                ),
                provider_metrics AS (
                    SELECT COUNT(*) AS total_providers
                    FROM gold.dim_provider
                )
                SELECT
                    CURRENT_TIMESTAMP AS generated_at,
                    m.total_members,
                    p.total_policies,
                    p.active_policies,
                    pr.total_providers,
                    c.total_claims,
                    c.total_claim_amount,
                    c.total_approved_amount,
                    c.approved_claims,
                    c.rejected_claims,
                    c.pending_claims,
                    c.paid_claims,

                    ROUND(
                        100.0 * c.approved_claims
                        / NULLIF(
                            c.approved_claims + c.rejected_claims,
                            0
                        ),
                        2
                    ) AS adjudicated_approval_rate_pct,

                    p.total_annual_premium,
                    p.total_sum_insured,
                    pay.total_payment_transactions,
                    pay.total_payments,

                    ROUND(
                        c.total_claim_amount
                        / NULLIF(c.total_claims, 0),
                        2
                    ) AS average_claim_amount

                FROM claim_metrics c
                CROSS JOIN policy_metrics p
                CROSS JOIN payment_metrics pay
                CROSS JOIN member_metrics m
                CROSS JOIN provider_metrics pr
                """,
            )

            results["monthly_claim_analytics"] = execute_model(
                connection,
                "monthly_claim_analytics",
                """
                CREATE OR REPLACE TABLE gold.monthly_claim_analytics AS
                SELECT
                    d.year,
                    d.month,
                    d.year_month,
                    COUNT(*) AS total_claims,
                    SUM(c.claim_amount) AS total_claim_amount,
                    SUM(c.approved_amount) AS total_approved_amount,

                    COUNT(*) FILTER (
                        WHERE c.claim_status = 'REJECTED'
                    ) AS rejected_claims,

                    COUNT(*) FILTER (
                        WHERE c.claim_status IN (
                            'SUBMITTED', 'UNDER_REVIEW'
                        )
                    ) AS pending_claims,

                    ROUND(
                        AVG(c.claim_amount),
                        2
                    ) AS average_claim_amount

                FROM gold.fact_claims c

                INNER JOIN gold.dim_date d
                    ON c.claim_date_key = d.date_key

                GROUP BY
                    d.year,
                    d.month,
                    d.year_month

                ORDER BY
                    d.year,
                    d.month
                """,
            )

            results["provider_performance"] = execute_model(
                connection,
                "provider_performance",
                """
                CREATE OR REPLACE TABLE gold.provider_performance AS
                SELECT
                    p.provider_id,
                    p.provider_name,
                    p.provider_type,
                    p.city,
                    p.state,
                    p.network_status,
                    p.specialty,

                    COUNT(c.claim_id) AS total_claims,
                    COALESCE(SUM(c.claim_amount), 0)
                        AS total_claim_amount,

                    COALESCE(SUM(c.approved_amount), 0)
                        AS total_approved_amount,

                    COUNT(c.claim_id) FILTER (
                        WHERE c.claim_status = 'REJECTED'
                    ) AS rejected_claims,

                    ROUND(
                        AVG(c.claim_amount),
                        2
                    ) AS average_claim_amount

                FROM gold.dim_provider p

                LEFT JOIN gold.fact_claims c
                    ON p.provider_id = c.provider_id

                GROUP BY
                    p.provider_id,
                    p.provider_name,
                    p.provider_type,
                    p.city,
                    p.state,
                    p.network_status,
                    p.specialty
                """,
            )

            results["claim_status_analytics"] = execute_model(
                connection,
                "claim_status_analytics",
                """
                CREATE OR REPLACE TABLE gold.claim_status_analytics AS
                SELECT
                    claim_status,
                    COUNT(*) AS claim_count,
                    SUM(claim_amount) AS total_claim_amount,
                    SUM(approved_amount) AS total_approved_amount,
                    ROUND(
                        AVG(claim_amount),
                        2
                    ) AS average_claim_amount

                FROM gold.fact_claims

                GROUP BY claim_status
                ORDER BY claim_count DESC
                """,
            )

            # Verify fact table grain and dimension key coverage.
            print("\n4. RUNNING GOLD INTEGRITY CHECKS")
            print("-" * 72)

            expected_counts = {
                "fact_claims": connection.execute(
                    "SELECT COUNT(*) FROM silver.claims"
                ).fetchone()[0],
                "fact_payments": connection.execute(
                    "SELECT COUNT(*) FROM silver.payments"
                ).fetchone()[0],
                "fact_authorizations": connection.execute(
                    "SELECT COUNT(*) FROM silver.authorizations"
                ).fetchone()[0],
                "fact_claim_line_items": connection.execute(
                    "SELECT COUNT(*) FROM silver.claim_line_items"
                ).fetchone()[0],
            }

            for table, expected in expected_counts.items():
                actual = results[table]

                if actual != expected:
                    raise RuntimeError(
                        f"{table}: expected {expected}, got {actual}"
                    )

                print(
                    f"PASS | {table}: "
                    f"{actual:,} rows match Silver"
                )

            # Fact-to-dimension key checks.
            integrity_checks = [
                (
                    "Claims have valid member keys",
                    """
                    SELECT COUNT(*)
                    FROM gold.fact_claims f
                    LEFT JOIN gold.dim_member d
                        ON f.member_id = d.member_id
                    WHERE d.member_id IS NULL
                    """,
                ),
                (
                    "Claims have valid policy keys",
                    """
                    SELECT COUNT(*)
                    FROM gold.fact_claims f
                    LEFT JOIN gold.dim_policy d
                        ON f.policy_id = d.policy_id
                    WHERE d.policy_id IS NULL
                    """,
                ),
                (
                    "Claims have valid provider keys",
                    """
                    SELECT COUNT(*)
                    FROM gold.fact_claims f
                    LEFT JOIN gold.dim_provider d
                        ON f.provider_id = d.provider_id
                    WHERE d.provider_id IS NULL
                    """,
                ),
                (
                    "Claim dates exist in date dimension",
                    """
                    SELECT COUNT(*)
                    FROM gold.fact_claims f
                    LEFT JOIN gold.dim_date d
                        ON f.claim_date_key = d.date_key
                    WHERE d.date_key IS NULL
                    """,
                ),
            ]

            for label, sql in integrity_checks:
                failures = connection.execute(sql).fetchone()[0]

                if failures:
                    raise RuntimeError(
                        f"Integrity check failed: {label} "
                        f"({failures} records)"
                    )

                print(f"PASS | {label}")

            connection.execute("COMMIT")

        except Exception:
            connection.execute("ROLLBACK")
            raise

    except Exception:
        logger.exception("Gold transformation failed.")
        raise

    finally:
        connection.close()

    summary = {
        "completed_at": utc_now(),
        "status": "SUCCESS",
        "models_created": len(results),
        "tables": results,
        "total_fact_rows": sum(
            results[name]
            for name in expected_counts
        ),
    }

    AUDIT_PATH.write_text(
        json.dumps(summary, indent=4),
        encoding="utf-8",
    )

    print("\n" + "=" * 72)
    print("GOLD WAREHOUSE COMPLETED")
    print("=" * 72)

    for name, count in results.items():
        print(f"{name:<32} {count:>10,} rows")

    print("-" * 72)
    print(f"Models created   : {len(results)}")
    print(f"Fact records     : {summary['total_fact_rows']:,}")
    print("Integrity checks : PASSED")
    print("Status           : SUCCESS")
    print(f"Audit report     : {AUDIT_PATH}")
    print("=" * 72)


if __name__ == "__main__":
    main()
