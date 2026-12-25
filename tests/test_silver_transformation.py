import pandas as pd
import pytest

from ingestion.silver_transformation import (
    cast_types,
    validate_dataset,
)


@pytest.fixture
def members():
    return pd.DataFrame({
        "member_id": ["M001", "M002"],
        "first_name": ["Asha", "Ravi"],
        "last_name": ["Sharma", "Kumar"],
        "date_of_birth": ["1995-01-15", "1990-06-20"],
        "gender": ["F", "M"],
        "state": ["Telangana", "Karnataka"],
        "member_since": ["2024-01-01", "2024-02-01"],
    })


@pytest.fixture
def policies():
    return pd.DataFrame({
        "policy_id": ["P001", "P002"],
        "member_id": ["M001", "M002"],
        "policy_type": ["Individual", "Family"],
        "sum_insured": [500000, 1000000],
        "annual_premium": [12000, 24000],
        "effective_date": ["2025-01-01", "2025-01-01"],
        "expiry_date": ["2025-12-31", "2025-12-31"],
    })


def test_valid_members_pass(members):
    valid, quarantine = validate_dataset(
        "members", members, {}
    )

    assert len(valid) == 2
    assert quarantine.empty
    assert "_silver_processed_at" in valid.columns


def test_duplicate_member_is_quarantined(members):
    members.loc[1, "member_id"] = "M001"

    valid, quarantine = validate_dataset(
        "members", members, {}
    )

    assert len(valid) == 1
    assert len(quarantine) == 1
    assert "duplicate primary key" in (
        quarantine.iloc[0]["_quarantine_reason"]
    )


def test_missing_required_field_is_quarantined(members):
    members.loc[0, "first_name"] = None

    valid, quarantine = validate_dataset(
        "members", members, {}
    )

    assert len(valid) == 1
    assert len(quarantine) == 1
    assert "missing required field" in (
        quarantine.iloc[0]["_quarantine_reason"]
    )


def test_invalid_date_is_quarantined(members):
    members.loc[0, "date_of_birth"] = "invalid-date"

    valid, quarantine = validate_dataset(
        "members", members, {}
    )

    assert len(valid) == 1
    assert len(quarantine) == 1
    assert "invalid date" in (
        quarantine.iloc[0]["_quarantine_reason"]
    )


def test_valid_policies_pass(members, policies):
    clean_members, _ = validate_dataset(
        "members", members, {}
    )

    valid, quarantine = validate_dataset(
        "policies",
        policies,
        {"members": clean_members},
    )

    assert len(valid) == 2
    assert quarantine.empty


def test_unknown_member_is_quarantined(members, policies):
    clean_members, _ = validate_dataset(
        "members", members, {}
    )

    policies.loc[0, "member_id"] = "UNKNOWN"

    valid, quarantine = validate_dataset(
        "policies",
        policies,
        {"members": clean_members},
    )

    assert len(valid) == 1
    assert len(quarantine) == 1
    assert "unknown members reference" in (
        quarantine.iloc[0]["_quarantine_reason"]
    )


def test_negative_premium_is_quarantined(members, policies):
    clean_members, _ = validate_dataset(
        "members", members, {}
    )

    policies.loc[0, "annual_premium"] = -100

    valid, quarantine = validate_dataset(
        "policies",
        policies,
        {"members": clean_members},
    )

    assert len(valid) == 1
    assert len(quarantine) == 1
    assert "annual_premium must be positive" in (
        quarantine.iloc[0]["_quarantine_reason"]
    )


def test_invalid_policy_date_range(members, policies):
    clean_members, _ = validate_dataset(
        "members", members, {}
    )

    policies.loc[0, "expiry_date"] = "2024-12-31"

    valid, quarantine = validate_dataset(
        "policies",
        policies,
        {"members": clean_members},
    )

    assert len(valid) == 1
    assert len(quarantine) == 1
    assert "policy effective date must precede expiry date" in (
        quarantine.iloc[0]["_quarantine_reason"]
    )


def test_missing_required_column_raises_error(members):
    members = members.drop(columns=["first_name"])

    with pytest.raises(ValueError, match="missing required column"):
        validate_dataset("members", members, {})


def test_numeric_type_conversion(policies):
    policies["annual_premium"] = ["12000", "24000"]

    config = {
        "dates": ["effective_date", "expiry_date"],
        "numbers": ["annual_premium"],
    }

    result = cast_types(policies, config)

    assert pd.api.types.is_numeric_dtype(
        result["annual_premium"]
    )
    assert result["annual_premium"].iloc[0] == 12000