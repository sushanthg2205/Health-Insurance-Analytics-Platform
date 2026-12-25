import json

import duckdb
import pytest

from ingestion import gold_transformation as gold


@pytest.fixture
def silver_database(tmp_path, monkeypatch):
    """Create an isolated Silver database for Gold tests."""
    db_path = tmp_path / "test_health_insurance.duckdb"
    gold_dir = tmp_path / "gold"

    monkeypatch.setattr(gold, "DB_PATH", db_path)
    monkeypatch.setattr(gold, "GOLD_DIR", gold_dir)
    monkeypatch.setattr(
        gold,
        "AUDIT_PATH",
        gold_dir / "gold_transformation_audit.json",
    )

    connection = duckdb.connect(str(db_path))

    try:
        connection.execute("CREATE SCHEMA silver")

        connection.execute("""
            CREATE TABLE silver.members AS
            SELECT * FROM (
                VALUES
                    ('M001', 'Asha', 'Sharma',
                     DATE '1995-01-15', 'F',
                     'Hyderabad', 'Telangana', '500001',
                     DATE '2024-01-01'),
                    ('M002', 'Ravi', 'Kumar',
                     DATE '1990-06-20', 'M',
                     'Bengaluru', 'Karnataka', '560001',
                     DATE '2024-02-01')
            ) AS t(
                member_id, first_name, last_name,
                date_of_birth, gender, city, state,
                postal_code, member_since
            )
        """)

        connection.execute("""
            CREATE TABLE silver.policies AS
            SELECT * FROM (
                VALUES
                    ('P001', 'M001', 'Individual', 'Basic',
                     500000, 12000, 1000, 10,
                     DATE '2025-01-01', DATE '2025-12-31',
                     'ACTIVE'),
                    ('P002', 'M002', 'Family', 'Premium',
                     1000000, 24000, 2000, 5,
                     DATE '2025-01-01', DATE '2025-12-31',
                     'EXPIRED')
            ) AS t(
                policy_id, member_id, policy_type,
                plan_name, sum_insured, annual_premium,
                deductible, co_payment_pct,
                effective_date, expiry_date, policy_status
            )
        """)

        connection.execute("""
            CREATE TABLE silver.providers AS
            SELECT * FROM (
                VALUES
                    ('PR001', 'Hospital A', 'Hospital',
                     'Hyderabad', 'Telangana', '500001',
                     'IN_NETWORK', 'General'),
                    ('PR002', 'Clinic B', 'Clinic',
                     'Bengaluru', 'Karnataka', '560001',
                     'OUT_OF_NETWORK', 'Dental'),
                    ('PR003', 'Hospital C', 'Hospital',
                     'Hyderabad', 'Telangana', '500002',
                     'IN_NETWORK', 'Cardiology')
            ) AS t(
                provider_id, provider_name, provider_type,
                city, state, postal_code, network_status,
                specialty
            )
        """)

        connection.execute("""
            CREATE TABLE silver.claims AS
            SELECT * FROM (
                VALUES
                    ('C001', 'P001', 'M001', 'PR001',
                     DATE '2025-01-10', DATE '2025-01-15',
                     'Medical', 'General checkup',
                     'PAID', 'Online', 10000, 8000),
                    ('C002', 'P002', 'M002', 'PR002',
                     DATE '2025-02-05', DATE '2025-02-10',
                     'Dental', 'Dental treatment',
                     'REJECTED', 'Online', 5000, 0),
                    ('C003', 'P001', 'M001', 'PR001',
                     DATE '2025-02-12', NULL,
                     'Medical', 'Consultation',
                     'UNDER_REVIEW', 'Branch', 15000, 0)
            ) AS t(
                claim_id, policy_id, member_id, provider_id,
                claim_date, processed_date, claim_type,
                diagnosis, claim_status, submission_channel,
                claim_amount, approved_amount
            )
        """)

        connection.execute("""
            CREATE TABLE silver.payments AS
            SELECT * FROM (
                VALUES
                    ('PAY001', 'C001', DATE '2025-01-16',
                     8000, 'Bank Transfer', 'SUCCESS', 'TX001')
            ) AS t(
                payment_id, claim_id, payment_date,
                payment_amount, payment_method,
                payment_status, transaction_reference
            )
        """)

        connection.execute("""
            CREATE TABLE silver.authorizations AS
            SELECT * FROM (
                VALUES
                    ('A001', 'P001', 'M001', 'PR001',
                     DATE '2025-01-05', DATE '2025-01-06',
                     10000, 8000, 'APPROVED', 'Medical')
            ) AS t(
                authorization_id, policy_id, member_id,
                provider_id, request_date, decision_date,
                requested_amount, approved_amount,
                authorization_status, treatment_type
            )
        """)

        connection.execute("""
            CREATE TABLE silver.claim_line_items AS
            SELECT * FROM (
                VALUES
                    ('L001', 'C001', 'Consultation',
                     'General checkup', 1, 10000, 10000),
                    ('L002', 'C002', 'Dental service',
                     'Dental treatment', 1, 5000, 5000),
                    ('L003', 'C003', 'Consultation',
                     'Consultation', 1, 15000, 15000)
            ) AS t(
                claim_line_id, claim_id, service_name,
                diagnosis, quantity, unit_amount, line_amount
            )
        """)

    finally:
        connection.close()

    return db_path


@pytest.fixture
def gold_database(silver_database):
    """Run the real Gold transformation on the temporary database."""
    gold.main()
    return silver_database


def query_one(db_path, sql):
    connection = duckdb.connect(str(db_path), read_only=True)

    try:
        return connection.execute(sql).fetchone()
    finally:
        connection.close()


def test_all_gold_tables_created(gold_database):
    expected = {
        "dim_member",
        "dim_policy",
        "dim_provider",
        "dim_date",
        "fact_claims",
        "fact_payments",
        "fact_authorizations",
        "fact_claim_line_items",
        "executive_kpis",
        "monthly_claim_analytics",
        "provider_performance",
        "claim_status_analytics",
    }

    connection = duckdb.connect(
        str(gold_database), read_only=True
    )

    try:
        rows = connection.execute("""
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'gold'
        """).fetchall()

        assert {row[0] for row in rows} == expected

    finally:
        connection.close()


@pytest.mark.parametrize(
    "table, expected_count",
    [
        ("dim_member", 2),
        ("dim_policy", 2),
        ("dim_provider", 3),
        ("fact_claims", 3),
        ("fact_payments", 1),
        ("fact_authorizations", 1),
        ("fact_claim_line_items", 3),
        ("monthly_claim_analytics", 2),
        ("provider_performance", 3),
        ("claim_status_analytics", 3),
        ("executive_kpis", 1),
    ],
)
def test_gold_table_counts(gold_database, table, expected_count):
    result = query_one(
        gold_database,
        f"SELECT COUNT(*) FROM gold.{table}",
    )

    assert result[0] == expected_count


def test_fact_counts_match_silver(gold_database):
    tables = [
        ("claims", "fact_claims"),
        ("payments", "fact_payments"),
        ("authorizations", "fact_authorizations"),
        ("claim_line_items", "fact_claim_line_items"),
    ]

    for silver_table, gold_table in tables:
        silver_count = query_one(
            gold_database,
            f"SELECT COUNT(*) FROM silver.{silver_table}",
        )[0]

        gold_count = query_one(
            gold_database,
            f"SELECT COUNT(*) FROM gold.{gold_table}",
        )[0]

        assert gold_count == silver_count


@pytest.mark.parametrize(
    "dimension, fact_key, dimension_key",
    [
        ("dim_member", "member_id", "member_id"),
        ("dim_policy", "policy_id", "policy_id"),
        ("dim_provider", "provider_id", "provider_id"),
        ("dim_date", "claim_date_key", "date_key"),
    ],
)
def test_claim_dimension_references(
    gold_database, dimension, fact_key, dimension_key
):
    result = query_one(
        gold_database,
        f"""
        SELECT COUNT(*)
        FROM gold.fact_claims f
        LEFT JOIN gold.{dimension} d
            ON f.{fact_key} = d.{dimension_key}
        WHERE d.{dimension_key} IS NULL
        """,
    )

    assert result[0] == 0


def test_executive_kpis(gold_database):
    result = query_one(
        gold_database,
        """
        SELECT
            total_members,
            total_policies,
            active_policies,
            total_providers,
            total_claims,
            total_claim_amount,
            total_approved_amount,
            approved_claims,
            rejected_claims,
            pending_claims,
            paid_claims,
            adjudicated_approval_rate_pct,
            total_annual_premium,
            total_sum_insured,
            total_payment_transactions,
            total_payments,
            average_claim_amount
        FROM gold.executive_kpis
        """,
    )

    assert result == (
        2, 2, 1, 3, 3,
        30000, 8000,
        1, 1, 1, 1,
        50.0,
        36000, 1500000,
        1, 8000, 10000,
    )


def test_monthly_analytics_reconcile(gold_database):
    result = query_one(
        gold_database,
        """
        SELECT
            SUM(total_claims),
            SUM(total_claim_amount),
            SUM(total_approved_amount),
            SUM(rejected_claims),
            SUM(pending_claims)
        FROM gold.monthly_claim_analytics
        """,
    )

    assert result == (3, 30000, 8000, 1, 1)


def test_provider_without_claims_is_retained(gold_database):
    result = query_one(
        gold_database,
        """
        SELECT total_claims, total_claim_amount
        FROM gold.provider_performance
        WHERE provider_id = 'PR003'
        """,
    )

    assert result == (0, 0)


def test_claim_status_analytics_reconcile(gold_database):
    result = query_one(
        gold_database,
        """
        SELECT
            SUM(claim_count),
            SUM(total_claim_amount),
            SUM(total_approved_amount)
        FROM gold.claim_status_analytics
        """,
    )

    assert result == (3, 30000, 8000)


def test_gold_audit_report(gold_database):
    report = json.loads(
        gold.AUDIT_PATH.read_text(encoding="utf-8")
    )

    assert report["status"] == "SUCCESS"
    assert report["models_created"] == 12
    assert report["total_fact_rows"] == 8
    assert report["tables"]["fact_claims"] == 3


def test_failed_transformation_rolls_back(gold_database):
    """A missing dimension reference must not replace valid Gold."""
    connection = duckdb.connect(str(gold_database))

    try:
        connection.execute("""
            UPDATE silver.claims
            SET provider_id = 'UNKNOWN'
            WHERE claim_id = 'C001'
        """)
    finally:
        connection.close()

    with pytest.raises(RuntimeError, match="fact_claims"):
        gold.main()

    # The previous successful Gold tables must remain intact.
    assert query_one(
        gold_database,
        "SELECT COUNT(*) FROM gold.fact_claims",
    )[0] == 3

    assert query_one(
        gold_database,
        """
        SELECT total_claims, total_claim_amount
        FROM gold.executive_kpis
        """,
    ) == (3, 30000)
