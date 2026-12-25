
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "data" / "bronze" / "health_insurance.duckdb"


st.set_page_config(
    page_title="Health Insurance Analytics",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ---------------------------------------------------------
# DATABASE
# ---------------------------------------------------------

@st.cache_data(ttl=60)
def load_data(query: str, params: tuple = ()) -> pd.DataFrame:
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found: {DB_PATH}")

    connection = duckdb.connect(str(DB_PATH), read_only=True)

    try:
        return connection.execute(query, params).fetchdf()
    finally:
        connection.close()


def currency(value: float) -> str:
    if pd.isna(value):
        value = 0

    return f"₹{value:,.0f}"


def metric_card(label: str, value: str, help_text: str = "") -> None:
    st.metric(label=label, value=value, help=help_text or None)


# ---------------------------------------------------------
# FILTER DATA
# ---------------------------------------------------------

@st.cache_data(ttl=60)
def get_filter_options():
    states = load_data("""
        SELECT DISTINCT state
        FROM gold.dim_member
        WHERE state IS NOT NULL
        ORDER BY state
    """)["state"].tolist()

    statuses = load_data("""
        SELECT DISTINCT claim_status
        FROM gold.fact_claims
        WHERE claim_status IS NOT NULL
        ORDER BY claim_status
    """)["claim_status"].tolist()

    policy_types = load_data("""
        SELECT DISTINCT policy_type
        FROM gold.dim_policy
        WHERE policy_type IS NOT NULL
        ORDER BY policy_type
    """)["policy_type"].tolist()

    date_limits = load_data("""
        SELECT
            MIN(claim_date) AS min_date,
            MAX(claim_date) AS max_date
        FROM gold.fact_claims
    """)

    return states, statuses, policy_types, date_limits


# ---------------------------------------------------------
# CLAIM QUERY
# ---------------------------------------------------------

def get_claims(
    states: list,
    statuses: list,
    policy_types: list,
    start_date,
    end_date,
) -> pd.DataFrame:

    conditions = [
        "c.claim_date BETWEEN ? AND ?"
    ]

    params = [start_date, end_date]

    if states:
        placeholders = ",".join(["?"] * len(states))
        conditions.append(f"m.state IN ({placeholders})")
        params.extend(states)

    if statuses:
        placeholders = ",".join(["?"] * len(statuses))
        conditions.append(f"c.claim_status IN ({placeholders})")
        params.extend(statuses)

    if policy_types:
        placeholders = ",".join(["?"] * len(policy_types))
        conditions.append(f"p.policy_type IN ({placeholders})")
        params.extend(policy_types)

    where_clause = " AND ".join(conditions)

    query = f"""
        SELECT
            c.claim_id,
            c.member_id,
            c.policy_id,
            c.provider_id,
            c.claim_date,
            c.processed_date,
            c.claim_type,
            c.diagnosis,
            c.claim_status,
            c.submission_channel,
            c.claim_amount,
            c.approved_amount,
            p.policy_type,
            m.state AS member_state,
            pr.provider_name,
            pr.network_status,
            pr.specialty AS provider_specialty

        FROM gold.fact_claims c

        LEFT JOIN gold.dim_member m
            ON c.member_id = m.member_id

        LEFT JOIN gold.dim_policy p
            ON c.policy_id = p.policy_id

        LEFT JOIN gold.dim_provider pr
            ON c.provider_id = pr.provider_id

        WHERE {where_clause}

        ORDER BY c.claim_date DESC
    """

    return load_data(query, tuple(params))


# ---------------------------------------------------------
# HEADER
# ---------------------------------------------------------

st.title("🏥 Health Insurance Analytics Platform")

st.markdown(
    """
    An end-to-end insurance analytics platform built with
    **Python, DuckDB, Pandas, Plotly and Streamlit**.

    Explore insurance claims, payments, providers, policies,
    and business performance.
    """
)

if not DB_PATH.exists():
    st.error(f"Database not found: {DB_PATH}")
    st.stop()


# ---------------------------------------------------------
# SIDEBAR FILTERS
# ---------------------------------------------------------

try:
    states, statuses, policy_types, date_limits = get_filter_options()

    minimum_date = pd.to_datetime(
        date_limits.iloc[0]["min_date"]
    ).date()

    maximum_date = pd.to_datetime(
        date_limits.iloc[0]["max_date"]
    ).date()

    st.sidebar.title("Dashboard Filters")

    selected_states = st.sidebar.multiselect(
        "Member State",
        options=states,
        default=states,
    )

    selected_statuses = st.sidebar.multiselect(
        "Claim Status",
        options=statuses,
        default=statuses,
    )

    selected_policy_types = st.sidebar.multiselect(
        "Policy Type",
        options=policy_types,
        default=policy_types,
    )

    selected_dates = st.sidebar.date_input(
        "Claim Date Range",
        value=(minimum_date, maximum_date),
        min_value=minimum_date,
        max_value=maximum_date,
    )

    if not isinstance(selected_dates, (tuple, list)):
        st.warning("Please select a valid date range.")
        st.stop()

    if len(selected_dates) != 2:
        st.info("Select both a start date and an end date.")
        st.stop()

    start_date, end_date = selected_dates

    if start_date > end_date:
        st.error("Start date cannot be after end date.")
        st.stop()

    if st.sidebar.button("Refresh Dashboard", width="stretch"):
        st.cache_data.clear()
        st.rerun()

    claims = get_claims(
        selected_states,
        selected_statuses,
        selected_policy_types,
        start_date,
        end_date,
    )

except Exception as exc:
    st.error(f"Unable to load dashboard data: {exc}")
    st.stop()


# ---------------------------------------------------------
# FILTERED KPI CALCULATIONS
# ---------------------------------------------------------

total_claims = len(claims)

total_claim_amount = (
    claims["claim_amount"].sum()
    if total_claims else 0
)

total_approved_amount = (
    claims["approved_amount"].sum()
    if total_claims else 0
)

approved_count = int(
    claims["claim_status"].isin(
        ["PAID", "APPROVED", "PARTIALLY_PAID"]
    ).sum()
)

rejected_count = int(
    (claims["claim_status"] == "REJECTED").sum()
)

pending_count = int(
    claims["claim_status"].isin(
        ["SUBMITTED", "UNDER_REVIEW"]
    ).sum()
)

adjudicated = approved_count + rejected_count

approval_rate = (
    approved_count / adjudicated * 100
    if adjudicated else 0
)

average_claim = (
    total_claim_amount / total_claims
    if total_claims else 0
)


# ---------------------------------------------------------
# EXECUTIVE OVERVIEW
# ---------------------------------------------------------

overview_tab, claims_tab, provider_tab, policy_tab, explorer_tab = (
    st.tabs([
        "Executive Overview",
        "Claims Analytics",
        "Provider Performance",
        "Policy Analytics",
        "Data Explorer",
    ])
)


with overview_tab:

    st.subheader("Executive Overview")

    st.caption(
        "KPIs reflect the current dashboard filters."
    )

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        metric_card("Total Claims", f"{total_claims:,}")

    with col2:
        metric_card(
            "Claim Amount",
            currency(total_claim_amount),
        )

    with col3:
        metric_card(
            "Approved Amount",
            currency(total_approved_amount),
        )

    with col4:
        metric_card(
            "Approval Rate",
            f"{approval_rate:.2f}%",
        )

    col5, col6, col7, col8 = st.columns(4)

    with col5:
        metric_card(
            "Rejected Claims",
            f"{rejected_count:,}",
        )

    with col6:
        metric_card(
            "Pending Claims",
            f"{pending_count:,}",
        )

    with col7:
        metric_card(
            "Average Claim",
            currency(average_claim),
        )

    with col8:
        metric_card(
            "Adjudicated Claims",
            f"{adjudicated:,}",
        )

    st.divider()

    left, right = st.columns(2)

    with left:
        st.markdown("#### Claim Status Distribution")

        if total_claims:
            status_data = (
                claims.groupby("claim_status")
                .size()
                .reset_index(name="claim_count")
            )

            fig = px.pie(
                status_data,
                names="claim_status",
                values="claim_count",
                hole=0.55,
                title="Claims by Status",
            )

            st.plotly_chart(fig, width="stretch")
        else:
            st.info("No claims match the selected filters.")

    with right:
        st.markdown("#### Claims by Policy Type")

        if total_claims:
            policy_data = (
                claims.groupby("policy_type", dropna=False)
                .agg(
                    total_claims=("claim_id", "count"),
                    claim_amount=("claim_amount", "sum"),
                )
                .reset_index()
            )

            fig = px.bar(
                policy_data,
                x="policy_type",
                y="claim_amount",
                color="total_claims",
                title="Claim Amount by Policy Type",
                labels={
                    "policy_type": "Policy Type",
                    "claim_amount": "Claim Amount (INR)",
                    "total_claims": "Claims",
                },
            )

            st.plotly_chart(fig, width="stretch")
        else:
            st.info("No policy data available.")

    st.markdown("#### Monthly Claim Trend")

    if total_claims:
        monthly = (
            claims.assign(
                month=pd.to_datetime(claims["claim_date"])
                .dt.to_period("M")
                .astype(str)
            )
            .groupby("month")
            .agg(
                total_claims=("claim_id", "count"),
                claim_amount=("claim_amount", "sum"),
                approved_amount=("approved_amount", "sum"),
            )
            .reset_index()
        )

        fig = px.line(
            monthly,
            x="month",
            y=["claim_amount", "approved_amount"],
            markers=True,
            title="Monthly Claim and Approved Amount",
            labels={
                "month": "Month",
                "value": "Amount (INR)",
                "variable": "Metric",
            },
        )

        st.plotly_chart(fig, width="stretch")


# ---------------------------------------------------------
# CLAIMS ANALYTICS
# ---------------------------------------------------------

with claims_tab:

    st.subheader("Claims Analytics")

    left, right = st.columns(2)

    with left:
        st.markdown("#### Claim Amount by Diagnosis")

        if total_claims:
            diagnosis = (
                claims.groupby("diagnosis", dropna=False)
                .agg(
                    claim_amount=("claim_amount", "sum"),
                    claim_count=("claim_id", "count"),
                )
                .reset_index()
                .sort_values("claim_amount", ascending=False)
                .head(15)
            )

            fig = px.bar(
                diagnosis,
                x="claim_amount",
                y="diagnosis",
                orientation="h",
                title="Top Diagnoses by Claim Amount",
                labels={
                    "claim_amount": "Claim Amount (INR)",
                    "diagnosis": "Diagnosis",
                },
            )

            fig.update_layout(yaxis={"categoryorder": "total ascending"})

            st.plotly_chart(fig, width="stretch")

    with right:
        st.markdown("#### Submission Channel")

        if total_claims:
            channel = (
                claims.groupby("submission_channel")
                .size()
                .reset_index(name="claim_count")
            )

            fig = px.bar(
                channel,
                x="submission_channel",
                y="claim_count",
                color="submission_channel",
                title="Claims by Submission Channel",
            )

            st.plotly_chart(fig, width="stretch")

    st.markdown("#### Approval and Rejection Summary")

    summary = pd.DataFrame({
        "Metric": [
            "Approved",
            "Rejected",
            "Pending",
        ],
        "Count": [
            approved_count,
            rejected_count,
            pending_count,
        ],
    })

    st.dataframe(
        summary,
        width="stretch",
        hide_index=True,
    )


# ---------------------------------------------------------
# PROVIDER PERFORMANCE
# ---------------------------------------------------------

with provider_tab:

    st.subheader("Provider Performance")

    if total_claims:
        provider_summary = (
            claims.groupby(
                [
                    "provider_id",
                    "provider_name",
                    "network_status",
                    "provider_specialty",
                ],
                dropna=False,
            )
            .agg(
                total_claims=("claim_id", "count"),
                total_claim_amount=("claim_amount", "sum"),
                approved_amount=("approved_amount", "sum"),
                rejected_claims=(
                    "claim_status",
                    lambda values: (values == "REJECTED").sum(),
                ),
            )
            .reset_index()
            .sort_values("total_claim_amount", ascending=False)
        )

        top_providers = provider_summary.head(15)

        fig = px.bar(
            top_providers,
            x="provider_name",
            y="total_claim_amount",
            color="network_status",
            title="Top Providers by Claim Amount",
            labels={
                "provider_name": "Provider",
                "total_claim_amount": "Claim Amount (INR)",
            },
        )

        fig.update_layout(xaxis_tickangle=-45)

        st.plotly_chart(fig, width="stretch")

        st.markdown("#### Provider Performance Details")

        st.dataframe(
            provider_summary,
            width="stretch",
            hide_index=True,
        )

    else:
        st.info("No provider data for the selected filters.")


# ---------------------------------------------------------
# POLICY ANALYTICS
# ---------------------------------------------------------

with policy_tab:

    st.subheader("Policy Analytics")

    policy_query = """
        SELECT
            p.policy_id,
            p.policy_type,
            p.plan_name,
            p.sum_insured,
            p.annual_premium,
            p.policy_status,
            p.member_id,
            m.state

        FROM gold.dim_policy p

        LEFT JOIN gold.dim_member m
            ON p.member_id = m.member_id

        ORDER BY p.annual_premium DESC
    """

    policies = load_data(policy_query)

    if selected_states:
        policies = policies[
            policies["state"].isin(selected_states)
        ]
    else:
        policies = policies.iloc[0:0]

    if selected_policy_types:
        policies = policies[
            policies["policy_type"].isin(selected_policy_types)
        ]
    else:
        policies = policies.iloc[0:0]

    col1, col2, col3 = st.columns(3)

    with col1:
        metric_card(
            "Policies",
            f"{len(policies):,}",
        )

    with col2:
        metric_card(
            "Annual Premium",
            currency(policies["annual_premium"].sum()),
        )

    with col3:
        metric_card(
            "Sum Insured",
            currency(policies["sum_insured"].sum()),
        )

    left, right = st.columns(2)

    with left:
        policy_type_summary = (
            policies.groupby("policy_type")
            .agg(
                policies=("policy_id", "count"),
                premium=("annual_premium", "sum"),
            )
            .reset_index()
        )

        if not policy_type_summary.empty:
            fig = px.bar(
                policy_type_summary,
                x="policy_type",
                y="premium",
                title="Annual Premium by Policy Type",
            )

            st.plotly_chart(fig, width="stretch")

    with right:
        policy_status = (
            policies.groupby("policy_status")
            .size()
            .reset_index(name="policy_count")
        )

        if not policy_status.empty:
            fig = px.pie(
                policy_status,
                names="policy_status",
                values="policy_count",
                hole=0.5,
                title="Policy Status Distribution",
            )

            st.plotly_chart(fig, width="stretch")

    st.markdown("#### Policy Records")

    st.dataframe(
        policies,
        width="stretch",
        hide_index=True,
    )


# ---------------------------------------------------------
# DATA EXPLORER
# ---------------------------------------------------------

with explorer_tab:

    st.subheader("Claims Data Explorer")

    st.write(
        f"Showing {len(claims):,} records matching the selected filters."
    )

    display_columns = [
        "claim_id",
        "member_id",
        "policy_id",
        "provider_name",
        "claim_date",
        "claim_type",
        "diagnosis",
        "claim_status",
        "claim_amount",
        "approved_amount",
        "policy_type",
        "member_state",
    ]

    if total_claims:
        st.dataframe(
            claims[display_columns],
            width="stretch",
            hide_index=True,
        )

        csv = claims[display_columns].to_csv(index=False).encode("utf-8")

        st.download_button(
            label="Download Filtered Claims CSV",
            data=csv,
            file_name="health_insurance_filtered_claims.csv",
            mime="text/csv",
        )

    else:
        st.info("No records available for export.")


# ---------------------------------------------------------
# FOOTER
# ---------------------------------------------------------

st.divider()

st.caption(
    "Health Insurance Analytics Platform | "
    "Python · DuckDB · Pandas · Plotly · Streamlit | "
    "Synthetic demonstration data"
)
