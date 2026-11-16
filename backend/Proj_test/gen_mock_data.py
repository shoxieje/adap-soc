import json
import random
from datetime import date
from pathlib import Path

NUM_RECORDS = 100
RANDOM_SEED = 42

OUTPUT_DIR = Path("data")
OUTPUT_FILE = OUTPUT_DIR / "mock_cases.json"

random.seed(RANDOM_SEED)

def generate_case(case_number: int) -> dict:

    # Generate fake customer information
    birth_date = date(
        random.randint(1980, 2005),
        random.randint(1, 12),
        random.randint(1, 28)
    )

    # Generate OCR status
    ocr_status = random.choices(
        ["SUCCESS", "FAILED"],
        weights=[85, 15]
    )[0]

    # Generate Face Matching score
    face_score = round(random.uniform(0.3, 1.0), 2)

    # Generate Liveness status
    liveness_status = random.choices(
        ["PASS", "FAIL"],
        weights=[90, 10]
    )[0]

    # Generate data consistency
    data_consistency = random.choices(
        [True, False],
        weights=[90, 10]
    )[0]

    # Simulate missing data
    if random.random() < 0.05:
        face_score = None

    if random.random() < 0.05:
        data_consistency = None

    # Determine expected decision
    if (
        ocr_status == "FAILED"
        or liveness_status == "FAIL"
        or (
            face_score is not None
            and face_score < 0.60
        )
        or data_consistency is False
    ):
        decision = "AMBER"

    elif (
        face_score is not None
        and face_score >= 0.85
        and data_consistency is True
    ):
        decision = "GREEN"

    else:
        decision = "AMBER"

    return {
        "case_id": f"CASE_{case_number:03d}",
        "full_name": f"TEST_USER_{case_number:03d}",
        "date_of_birth": birth_date.isoformat(),
        "document_number": f"TEST-ID-{case_number:06d}",
        "ocr_status": ocr_status,
        "face_match_score": face_score,
        "liveness_status": liveness_status,
        "data_consistency": data_consistency,
        "expected_decision": decision
    }


# =====================================
# GENERATE DATASET
# =====================================

def generate_dataset(num_records: int) -> list:

    dataset = []

    for i in range(1, num_records + 1):
        case = generate_case(i)
        dataset.append(case)

    return dataset


# =====================================
# SAVE JSON
# =====================================

def save_dataset(dataset: list):

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    with open(
        OUTPUT_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            dataset,
            file,
            indent=4,
            ensure_ascii=False
        )

    print(f"Generated {len(dataset)} records")
    print(f"Saved to: {OUTPUT_FILE}")


# =====================================
# MAIN
# =====================================

if __name__ == "__main__":

    dataset = generate_dataset(NUM_RECORDS)

    save_dataset(dataset)