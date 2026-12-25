
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"

failures: list[str] = []
checks_passed = 0


def check(condition: bool, description: str) -> None:
    global checks_passed

    if condition:
        checks_passed += 1
        print(f"PASS | {description}")
    else:
        failures.append(description)
        print(f"FAIL | {description}")


def load_dataset(name: str) -> pd.DataFrame:
    path = RAW_DIR / f"{name}.csv"

    if not path.exists():
        raise FileNotFoundError(f"Missing dataset: {path}")

    return pd.read_csv(path)


def main() -> None:
    print("=" * 65)
    print("HEALTH INSURANCE DATA QUALITY VALIDATION")
    print("=" * 65)

    names = [
        "members",
        "policies",
        "providers",
        "claims",
        "claim_line_items",
        "payments",
        "authorizations",
    ]

    data = {name: load_dataset(name) for name in names}

    members = data["members"]
    policies = data["policies"]
    providers = data["providers"]
    claims = data["claims"]
    lines = data["claim_line_items"]
    payments = data["payments"]
    authorizations = data["authorizations"]

    print("\n1. DATASET VOLUME CHECKS")
    print("-" * 65)

    expected_counts = {
        "members": 5000,
        "policies": 5000,
        "providers": 250,
        "claims": 12000,
        "authorizations": 5000,
    }

    for name, expected in expected_counts.items():
        check(
            len(data[name]) == expected,
            f"{name}: expected {expected:,}, found {len(data[name]):,}",
        )

    check(len(lines) > len(claims), "Claim line items exceed claims")
    check(len(payments) > 0, "Payment records are present")

    print("\n2. PRIMARY KEY CHECKS")
    print("-" * 65)

    primary_keys = {
        "members": "member_id",
        "policies": "policy_id",
        "providers": "provider_id",
        "claims": "claim_id",
        "claim_line_items": "claim_line_id",
        "payments": "payment_id",
        "authorizations": "authorization_id",
    }

    for name, column in primary_keys.items():
        frame = data[name]

        check(
            frame[column].notna().all(),
            f"{name}.{column}: no missing primary keys",
        )

        check(
            frame[column].is_unique,
            f"{name}.{column}: all values are unique",
        )

    print("\n3. REQUIRED FIELD CHECKS")
    print("-" * 65)

    required_fields = {
        "members": [
            "member_id", "first_name", "last_name",
            "date_of_birth", "gender", "state",
        ],
        "policies": [
            "policy_id", "member_id", "policy_type",
            "sum_insured", "annual_premium",
            "effective_date", "expiry_date",
        ],
        "providers": [
            "provider_id", "provider_name",
            "provider_type", "state",
        ],
        "claims": [
            "claim_id", "policy_id", "member_id",
            "provider_id", "claim_date", "claim_amount",
            "approved_amount", "claim_status",
        ],
        "claim_line_items": [
            "claim_line_id", "claim_id",
            "service_name", "line_amount",
        ],
        "payments": [
            "payment_id", "claim_id",
            "payment_amount", "payment_status",
        ],
        "authorizations": [
            "authorization_id", "policy_id",
            "member_id", "provider_id",
            "requested_amount", "authorization_status",
        ],
    }

    for name, columns in required_fields.items():
        for column in columns:
            check(
                data[name][column].notna().all(),
                f"{name}.{column}: required values are populated",
            )

    print("\n4. FOREIGN KEY CHECKS")
    print("-" * 65)

    member_ids = set(members["member_id"])
    policy_ids = set(policies["policy_id"])
    provider_ids = set(providers["provider_id"])
    claim_ids = set(claims["claim_id"])

    check(
        policies["member_id"].isin(member_ids).all(),
        "Every policy references an existing member",
    )

    check(
        claims["policy_id"].isin(policy_ids).all(),
        "Every claim references an existing policy",
    )

    check(
        claims["member_id"].isin(member_ids).all(),
        "Every claim references an existing member",
    )

    check(
        claims["provider_id"].isin(provider_ids).all(),
        "Every claim references an existing provider",
    )

    check(
        lines["claim_id"].isin(claim_ids).all(),
        "Every claim line references an existing claim",
    )

    check(
        payments["claim_id"].isin(claim_ids).all(),
        "Every payment references an existing claim",
    )

    check(
        authorizations["policy_id"].isin(policy_ids).all(),
        "Every authorization references an existing policy",
    )

    check(
        authorizations["member_id"].isin(member_ids).all(),
        "Every authorization references an existing member",
    )

    check(
        authorizations["provider_id"].isin(provider_ids).all(),
        "Every authorization references an existing provider",
    )

    print("\n5. BUSINESS RULE CHECKS")
    print("-" * 65)

    check(
        (policies["sum_insured"] > 0).all(),
        "Policy sum insured must be positive",
    )

    check(
        (policies["annual_premium"] > 0).all(),
        "Annual premiums must be positive",
    )

    check(
        (claims["claim_amount"] > 0).all(),
        "Claim amounts must be positive",
    )

    check(
        (claims["approved_amount"] >= 0).all(),
        "Approved amounts cannot be negative",
    )

    check(
        (
            claims["approved_amount"] <= claims["claim_amount"]
        ).all(),
        "Approved amounts cannot exceed claim amounts",
    )

    check(
        (lines["line_amount"] > 0).all(),
        "Claim line amounts must be positive",
    )

    check(
        (payments["payment_amount"] > 0).all(),
        "Payment amounts must be positive",
    )

    check(
        (authorizations["requested_amount"] > 0).all(),
        "Authorization requested amounts must be positive",
    )

    check(
        (
            authorizations["approved_amount"]
            <= authorizations["requested_amount"]
        ).all(),
        "Authorization approvals cannot exceed requested amounts",
    )

    print("\n6. REFERENTIAL CONSISTENCY CHECKS")
    print("-" * 65)

    claim_policy = claims.merge(
        policies[["policy_id", "member_id"]],
        on="policy_id",
        how="left",
        suffixes=("_claim", "_policy"),
    )

    check(
        (
            claim_policy["member_id_claim"]
            == claim_policy["member_id_policy"]
        ).all(),
        "Claim member must match the member on its policy",
    )

    auth_policy = authorizations.merge(
        policies[["policy_id", "member_id"]],
        on="policy_id",
        how="left",
        suffixes=("_auth", "_policy"),
    )

    check(
        (
            auth_policy["member_id_auth"]
            == auth_policy["member_id_policy"]
        ).all(),
        "Authorization member must match its policy member",
    )

    line_totals = (
        lines.groupby("claim_id")["line_amount"]
        .sum()
        .rename("line_total")
    )

    claim_totals = claims.set_index("claim_id")["claim_amount"]

    aligned_line_totals = line_totals.reindex(
        claim_totals.index, fill_value=0
    )

    check(
        (
            (aligned_line_totals - claim_totals).abs() < 0.02
        ).all(),
        "Claim amounts equal the sum of their line items",
    )

    payment_totals = (
        payments.groupby("claim_id")["payment_amount"]
        .sum()
    )

    paid_claims = claims[
        claims["claim_status"].isin(["PAID", "PARTIALLY_PAID"])
    ].set_index("claim_id")

    actual_payments = payment_totals.reindex(
        paid_claims.index, fill_value=0
    )

    check(
        (
            (actual_payments - paid_claims["approved_amount"]).abs()
            < 0.02
        ).all(),
        "Payments equal approved amounts for paid claims",
    )

    print("\n7. DATE VALIDATION")
    print("-" * 65)

    member_dob = pd.to_datetime(members["date_of_birth"])
    policy_start = pd.to_datetime(policies["effective_date"])
    policy_end = pd.to_datetime(policies["expiry_date"])
    claim_dates = pd.to_datetime(claims["claim_date"])

    check(
        (member_dob <= pd.Timestamp.today().normalize()).all(),
        "Member dates of birth are not in the future",
    )

    check(
        (policy_start <= policy_end).all(),
        "Policy effective dates precede expiry dates",
    )

    claim_policy_dates = claims.merge(
        policies[["policy_id", "effective_date", "expiry_date"]],
        on="policy_id",
        how="left",
    )

    claim_policy_dates["claim_date"] = pd.to_datetime(
        claim_policy_dates["claim_date"]
    )
    claim_policy_dates["effective_date"] = pd.to_datetime(
        claim_policy_dates["effective_date"]
    )
    claim_policy_dates["expiry_date"] = pd.to_datetime(
        claim_policy_dates["expiry_date"]
    )

    check(
        (
            (
                claim_policy_dates["claim_date"]
                >= claim_policy_dates["effective_date"]
            )
            & (
                claim_policy_dates["claim_date"]
                <= claim_policy_dates["expiry_date"]
            )
        ).all(),
        "Claims occur within their policy coverage dates",
    )

    print("\n" + "=" * 65)
    print("VALIDATION SUMMARY")
    print("=" * 65)
    print(f"Checks passed : {checks_passed}")
    print(f"Checks failed : {len(failures)}")

    if failures:
        print("\nFailed checks:")
        for failure in failures:
            print(f" - {failure}")

        print("\nDATA QUALITY STATUS: FAILED")
        sys.exit(1)

    print("\nDATA QUALITY STATUS: PASSED")
    print("All configured data quality checks passed.")


if __name__ == "__main__":
    main()
