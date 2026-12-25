from datetime import datetime, timedelta, timezone

from airflow import DAG
from airflow.operators.bash import BashOperator


PROJECT_ROOT = "/opt/project"

default_args = {
    "owner": "health-insurance-data-team",
    "depends_on_past": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=2),
}


with DAG(
    dag_id="health_insurance_medallion_pipeline",
    description="Automated Bronze to Silver to Gold health insurance pipeline",
    default_args=default_args,
    start_date=datetime(2026, 12, 24, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    tags=["health-insurance", "duckdb", "medallion"],
) as dag:

    bronze_ingestion = BashOperator(
        task_id="bronze_ingestion",
        bash_command=(
            "python "
            f"{PROJECT_ROOT}/ingestion/bronze_ingestion.py"
        ),
        env={
            "PYTHONPATH": PROJECT_ROOT,
            "PYTHONUNBUFFERED": "1",
        },
        append_env=True,
    )

    silver_transformation = BashOperator(
        task_id="silver_transformation",
        bash_command=(
            "python "
            f"{PROJECT_ROOT}/ingestion/silver_transformation.py"
        ),
        env={
            "PYTHONPATH": PROJECT_ROOT,
            "PYTHONUNBUFFERED": "1",
        },
        append_env=True,
    )

    gold_transformation = BashOperator(
        task_id="gold_transformation",
        bash_command=(
            "python "
            f"{PROJECT_ROOT}/ingestion/gold_transformation.py"
        ),
        env={
            "PYTHONPATH": PROJECT_ROOT,
            "PYTHONUNBUFFERED": "1",
        },
        append_env=True,
    )

    bronze_ingestion >> silver_transformation >> gold_transformation
