# Health Insurance Analytics Platform

An end-to-end health insurance data engineering and analytics platform built using Python, DuckDB, Apache Airflow, Docker, Streamlit and Plotly.

The platform processes synthetic insurance datasets through a medallion architecture, applies data quality checks, builds analytical tables and provides an interactive business intelligence dashboard.

## Business Problem

Health insurance companies need reliable and consistent data to monitor claims, policy performance, provider activity and payments.

Raw insurance data may contain missing values, duplicate identifiers, invalid dates and broken relationships. These issues can lead to inaccurate reporting and poor business decisions.

This project demonstrates how to build a validated, automated analytics pipeline that converts raw insurance data into business-ready insights.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Data engineering and transformation |
| Pandas | Data processing and validation |
| Faker | Synthetic data generation |
| DuckDB | Local analytical warehouse |
| Apache Airflow | Pipeline orchestration |
| Docker | Containerized orchestration |
| Streamlit | Interactive dashboard |
| Plotly | Data visualization |
| Pytest | Automated testing |

## Architecture

Synthetic insurance data flows through three medallion layers:

- Bronze: Raw data ingestion.
- Silver: Data validation, cleaning and quarantine.
- Gold: Analytical facts, dimensions and business KPIs.

Apache Airflow orchestrates the pipeline, DuckDB stores the analytical data, and Streamlit presents the results.

## Medallion Pipeline

### Bronze Layer
- Ingests synthetic insurance source datasets.
- Loads source records into DuckDB.

### Silver Layer
- Validates required fields and data types.
- Checks duplicate primary keys.
- Validates foreign key relationships.
- Applies business rules.
- Separates invalid records into quarantine.

### Gold Layer
- Builds analytical fact and dimension tables.
- Calculates executive KPIs.
- Generates monthly claims analytics.
- Produces provider performance reports.
- Performs integrity checks and records audit information.

## Analytical Data Model

### Dimension Tables
- dim_member
- dim_policy
- dim_provider
- dim_date

### Fact Tables
- fact_claims
- fact_payments
- fact_authorizations
- fact_claim_line_items

### Business Analytics Tables
- executive_kpis
- monthly_claim_analytics
- provider_performance
- claim_status_analytics

## Airflow Orchestration

DAG ID: `health_insurance_medallion_pipeline`

Execution order:

1. Bronze ingestion
2. Silver transformation
3. Gold transformation

The DAG is manually triggered and prevents overlapping pipeline runs.

Airflow runs inside Docker using Docker Compose.

## Interactive Dashboard

The Streamlit dashboard contains five sections:

1. Executive Overview
2. Claims Analytics
3. Provider Performance
4. Policy Analytics
5. Data Explorer

## Dataset

The platform uses approximately 68,944 synthetic records across seven source datasets:

- Members
- Policies
- Providers
- Claims
- Claim line items
- Payments
- Authorizations

No real patient information is required.

## Local Setup

### Prerequisites
- Python 3.11
- Git
- Docker Desktop with Docker Compose
- PowerShell

### Create a Virtual Environment

    python -m venv .venv
    .\.venv\Scripts\Activate.ps1

### Install Dependencies

    python -m pip install -r requirements.txt
    python -m pip check

### Generate Synthetic Data

    python scripts/generate_data.py

### Validate Source Data

    python scripts/validate_data.py

### Start Airflow

    docker compose up -d --build
    docker compose ps

Open the Airflow UI at http://localhost:8085.

Enable and manually trigger the health_insurance_medallion_pipeline DAG.

Verify that all three pipeline tasks complete successfully.

### Launch the Dashboard

    python -m streamlit run app/streamlit_app.py

Open http://localhost:8501.

### Stop Airflow

    docker compose down

## Automated Testing

Run the complete test suite:

    python -m pytest -v

Verified test results:

- Silver transformation: 10 passed
- Gold transformation: 23 passed
- Total: 33 passed

Tests cover data quality, transformation logic, analytical tables, KPI calculations, referential integrity, audit information and transaction rollback.

Gold transformation tests use isolated temporary databases.

## Security and Data Handling

- Uses synthetic insurance data.
- Excludes generated datasets and local databases from Git.
- Excludes environment files and Airflow runtime credentials.
- Supports local execution without a paid cloud account.

## Future Enhancements

- Snowflake cloud warehouse integration
- Snowpark transformations
- dbt models and automated data tests
- Incremental ingestion and change data capture
- Cloud object storage
- CI/CD pipeline
- Production monitoring and alerting

## Project Status

- [x] Synthetic data generation
- [x] Data validation
- [x] Bronze ingestion
- [x] Silver transformation
- [x] Gold analytics
- [x] Airflow orchestration
- [x] Streamlit dashboard
- [x] Automated testing
- [ ] Cloud warehouse deployment

## Author

Built as an end-to-end Data Engineering and Analytics portfolio project.
