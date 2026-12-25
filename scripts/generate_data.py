
from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
from faker import Faker


# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"

SEED = 42
NUM_MEMBERS = 5_000
NUM_PROVIDERS = 250
NUM_CLAIMS = 12_000
NUM_AUTHORIZATIONS = 5_000

random.seed(SEED)
fake = Faker("en_IN")
Faker.seed(SEED)

TODAY = date.today()

STATES = [
    "Telangana", "Karnataka", "Maharashtra", "Tamil Nadu",
    "Kerala", "Andhra Pradesh", "Delhi", "Gujarat",
    "Rajasthan", "West Bengal", "Uttar Pradesh",
    "Madhya Pradesh", "Punjab", "Haryana", "Odisha",
]

POLICY_TYPES = [
    "Individual", "Family Floater", "Senior Citizen",
    "Critical Illness", "Corporate",
]

CLAIM_TYPES = [
    "Hospitalization", "Daycare", "Pre-Hospitalization",
    "Post-Hospitalization", "Emergency",
]

DIAGNOSES = [
    "Cardiac condition", "Orthopedic treatment",
    "Respiratory infection", "Diabetes complication",
    "Gastrointestinal disorder", "Accidental injury",
    "Kidney disorder", "Neurological condition",
    "Maternity care", "General surgery",
    "Cancer treatment", "Eye treatment",
]

SERVICES = [
    "Room Charges", "Doctor Consultation", "Surgery",
    "Diagnostic Tests", "Medicines", "ICU Charges",
    "Nursing Charges", "Medical Supplies",
]

CLAIM_STATUSES = [
    "PAID", "APPROVED", "PARTIALLY_PAID",
    "REJECTED", "UNDER_REVIEW", "SUBMITTED",
]

AUTH_STATUSES = [
    "APPROVED", "REJECTED", "PENDING", "EXPIRED",
]


def random_date(start: date, end: date) -> date:
    """Return a random date between two dates, inclusive."""
    if end < start:
        end = start
    days = (end - start).days
    return start + timedelta(days=random.randint(0, days))


def save_dataset(name: str, records: list[dict]) -> int:
    """Save a list of records as a CSV file."""
    output_path = RAW_DIR / f"{name}.csv"
    dataframe = pd.DataFrame(records)
    dataframe.to_csv(output_path, index=False, encoding="utf-8")
    print(f"{name:<22} {len(dataframe):>10,} rows")
    return len(dataframe)


# ---------------------------------------------------------
# 1. Members
# ---------------------------------------------------------

def generate_members() -> list[dict]:
    records = []

    for number in range(1, NUM_MEMBERS + 1):
        records.append({
            "member_id": f"MEM{number:06d}",
            "first_name": fake.first_name(),
            "last_name": fake.last_name(),
            "date_of_birth": fake.date_of_birth(
                minimum_age=18, maximum_age=85
            ).isoformat(),
            "gender": random.choice(["Male", "Female", "Other"]),
            "email": fake.email(),
            "phone": fake.numerify("##########"),
            "city": fake.city(),
            "state": random.choice(STATES),
            "postal_code": fake.postcode(),
            "member_since": random_date(
                TODAY - timedelta(days=5 * 365), TODAY
            ).isoformat(),
            "created_at": datetime.now().isoformat(timespec="seconds"),
        })

    return records


# ---------------------------------------------------------
# 2. Policies
# ---------------------------------------------------------

def generate_policies(members: list[dict]) -> list[dict]:
    records = []

    for number, member in enumerate(members, start=1):
        start_date = random_date(
            TODAY - timedelta(days=3 * 365), TODAY
        )
        end_date = start_date + timedelta(days=365)
        status = "ACTIVE" if end_date >= TODAY else "EXPIRED"

        policy_type = random.choice(POLICY_TYPES)
        sum_insured = random.choice([
            300000, 500000, 750000, 1000000,
            1500000, 2000000, 2500000,
        ])

        annual_premium = round(
            sum_insured * random.uniform(0.025, 0.065), 2
        )

        records.append({
            "policy_id": f"POL{number:06d}",
            "member_id": member["member_id"],
            "policy_type": policy_type,
            "plan_name": f"{policy_type} Plan",
            "sum_insured": sum_insured,
            "annual_premium": annual_premium,
            "deductible": random.choice([0, 5000, 10000, 25000]),
            "co_payment_pct": random.choice([0, 10, 15, 20]),
            "effective_date": start_date.isoformat(),
            "expiry_date": end_date.isoformat(),
            "policy_status": status,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        })

    return records


# ---------------------------------------------------------
# 3. Healthcare providers
# ---------------------------------------------------------

def generate_providers() -> list[dict]:
    records = []

    for number in range(1, NUM_PROVIDERS + 1):
        records.append({
            "provider_id": f"PRV{number:05d}",
            "provider_name": f"{fake.last_name()} {random.choice(['Hospital', 'Medical Centre', 'Healthcare'])}",
            "provider_type": random.choice([
                "Hospital", "Clinic", "Diagnostic Centre",
            ]),
            "city": fake.city(),
            "state": random.choice(STATES),
            "postal_code": fake.postcode(),
            "network_status": random.choice([
                "IN_NETWORK", "OUT_OF_NETWORK",
            ]),
            "specialty": random.choice([
                "Multi-Specialty", "Cardiology", "Orthopedics",
                "Oncology", "General Medicine", "Neurology",
            ]),
        })

    return records


# ---------------------------------------------------------
# 4. Claims and claim line items
# ---------------------------------------------------------

def generate_claims(
    policies: list[dict],
    providers: list[dict],
) -> tuple[list[dict], list[dict]]:
    claims = []
    line_items = []

    for number in range(1, NUM_CLAIMS + 1):
        policy = random.choice(policies)
        provider = random.choice(providers)

        effective_date = date.fromisoformat(policy["effective_date"])
        expiry_date = date.fromisoformat(policy["expiry_date"])
        claim_date = random_date(
            effective_date, min(expiry_date, TODAY)
        )

        claim_id = f"CLM{number:07d}"
        status = random.choices(
            CLAIM_STATUSES,
            weights=[30, 15, 10, 12, 18, 15],
            k=1,
        )[0]

        number_of_lines = random.randint(2, 4)
        claim_total = 0.0

        for line_number in range(1, number_of_lines + 1):
            amount = round(random.uniform(500, 35000), 2)
            claim_total += amount

            line_items.append({
                "claim_line_id": f"{claim_id}-L{line_number:02d}",
                "claim_id": claim_id,
                "service_name": random.choice(SERVICES),
                "diagnosis": random.choice(DIAGNOSES),
                "quantity": random.randint(1, 3),
                "unit_amount": amount,
                "line_amount": amount,
            })

        claim_total = round(claim_total, 2)

        if status == "REJECTED":
            approved_amount = 0.0
        elif status == "UNDER_REVIEW" or status == "SUBMITTED":
            approved_amount = 0.0
        elif status == "PARTIALLY_PAID":
            approved_amount = round(claim_total * random.uniform(0.4, 0.8), 2)
        else:
            approved_amount = round(claim_total * random.uniform(0.8, 1.0), 2)

        claims.append({
            "claim_id": claim_id,
            "policy_id": policy["policy_id"],
            "member_id": policy["member_id"],
            "provider_id": provider["provider_id"],
            "claim_date": claim_date.isoformat(),
            "claim_type": random.choice(CLAIM_TYPES),
            "diagnosis": random.choice(DIAGNOSES),
            "claim_amount": claim_total,
            "approved_amount": approved_amount,
            "claim_status": status,
            "submission_channel": random.choice([
                "PORTAL", "MOBILE_APP", "HOSPITAL", "EMAIL",
            ]),
            "processed_date": (
                (claim_date + timedelta(days=random.randint(1, 30))).isoformat()
                if status in ["PAID", "APPROVED", "PARTIALLY_PAID", "REJECTED"]
                else None
            ),
        })

    return claims, line_items


# ---------------------------------------------------------
# 5. Claim payments
# ---------------------------------------------------------

def generate_payments(claims: list[dict]) -> list[dict]:
    records = []
    payment_number = 1

    for claim in claims:
        if claim["claim_status"] not in ["PAID", "PARTIALLY_PAID"]:
            continue

        approved_amount = claim["approved_amount"]

        if approved_amount <= 0:
            continue

        payment_date = date.fromisoformat(
            claim["processed_date"]
        ) + timedelta(days=random.randint(0, 7))

        # Split some payments into multiple transactions.
        if approved_amount >= 10000 and random.random() < 0.20:
            first_amount = round(approved_amount * 0.60, 2)
            amounts = [
                first_amount,
                round(approved_amount - first_amount, 2),
            ]
        else:
            amounts = [approved_amount]

        for amount in amounts:
            records.append({
                "payment_id": f"PAY{payment_number:07d}",
                "claim_id": claim["claim_id"],
                "payment_date": payment_date.isoformat(),
                "payment_amount": amount,
                "payment_method": random.choice([
                    "BANK_TRANSFER", "NEFT", "IMPS", "UPI",
                ]),
                "payment_status": "SUCCESS",
                "transaction_reference": f"TXN{fake.bothify('##########')}",
            })
            payment_number += 1
            payment_date += timedelta(days=random.randint(1, 3))

    return records


# ---------------------------------------------------------
# 6. Pre-authorization requests
# ---------------------------------------------------------

def generate_authorizations(
    policies: list[dict],
    providers: list[dict],
) -> list[dict]:
    records = []

    for number in range(1, NUM_AUTHORIZATIONS + 1):
        policy = random.choice(policies)
        provider = random.choice(providers)

        effective_date = date.fromisoformat(policy["effective_date"])
        expiry_date = date.fromisoformat(policy["expiry_date"])
        request_date = random_date(
            effective_date, min(expiry_date, TODAY)
        )

        status = random.choice(AUTH_STATUSES)
        requested_amount = round(random.uniform(5000, 250000), 2)

        approved_amount = (
            round(requested_amount * random.uniform(0.7, 1.0), 2)
            if status == "APPROVED"
            else 0.0
        )

        records.append({
            "authorization_id": f"AUTH{number:07d}",
            "policy_id": policy["policy_id"],
            "member_id": policy["member_id"],
            "provider_id": provider["provider_id"],
            "request_date": request_date.isoformat(),
            "requested_amount": requested_amount,
            "approved_amount": approved_amount,
            "authorization_status": status,
            "treatment_type": random.choice(CLAIM_TYPES),
            "decision_date": (
                (request_date + timedelta(days=random.randint(1, 5))).isoformat()
                if status in ["APPROVED", "REJECTED"]
                else None
            ),
        })

    return records


# ---------------------------------------------------------
# 7. Main execution
# ---------------------------------------------------------

def main() -> None:
    print("=" * 58)
    print("HEALTH INSURANCE SYNTHETIC DATA GENERATOR")
    print("=" * 58)

    RAW_DIR.mkdir(parents=True, exist_ok=True)

    print("\nGenerating datasets...\n")

    members = generate_members()
    policies = generate_policies(members)
    providers = generate_providers()
    claims, claim_lines = generate_claims(policies, providers)
    payments = generate_payments(claims)
    authorizations = generate_authorizations(policies, providers)

    datasets = {
        "members": members,
        "policies": policies,
        "providers": providers,
        "claims": claims,
        "claim_line_items": claim_lines,
        "payments": payments,
        "authorizations": authorizations,
    }

    summary = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "random_seed": SEED,
        "currency": "INR",
        "datasets": {},
    }

    for name, records in datasets.items():
        row_count = save_dataset(name, records)
        summary["datasets"][name] = row_count

    summary_path = RAW_DIR / "generation_summary.json"
    summary_path.write_text(
        json.dumps(summary, indent=4),
        encoding="utf-8",
    )

    print("\n" + "=" * 58)
    print("DATA GENERATION COMPLETED")
    print("=" * 58)
    print(f"Output directory: {RAW_DIR}")
    print(f"Total datasets: {len(datasets)}")
    print(f"Total records: {sum(summary['datasets'].values()):,}")
    print(f"Summary file: {summary_path}")


if __name__ == "__main__":
    main()
