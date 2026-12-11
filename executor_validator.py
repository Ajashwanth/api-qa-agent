import json
import time
from pathlib import Path
import httpx
import pytest
from jsonschema import validate, ValidationError

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_TEST_DATA_PATH = Path("generated_tests.json")


def load_test_cases(filepath: Path | str = DEFAULT_TEST_DATA_PATH) -> list[dict]:
    """Loads structured test scenarios from a JSON file."""
    path = Path(filepath)
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def execute_and_validate(base_url: str, test_case: dict) -> dict:
    """
    Deterministically executes a single test case via HTTPX and validates
    the response status code and JSON body against the OpenAPI response schema.
    """
    url = f"{base_url.rstrip('/')}{test_case['endpoint']}"
    method = test_case["method"].upper()
    expected_status = test_case["expected_status"]
    response_schemas = test_case.get("response_schemas", {})
    validation_errors = []

    start_time = time.perf_counter()
    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.request(
                method=method,
                url=url,
                params=test_case.get("query_params") or None,
                json=test_case.get("payload") if method in {"POST", "PUT", "PATCH"} else None,
            )
        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
    except httpx.RequestError as exc:
        return {
            "test_id": test_case["test_id"],
            "endpoint": test_case["endpoint"],
            "method": method,
            "category": test_case.get("category", "unknown"),
            "passed": False,
            "expected_status": expected_status,
            "actual_status": None,
            "latency_ms": 0.0,
            "response_body": None,
            "validation_errors": [f"Connection/Request Error: {exc}"],
        }

    # 1. Deterministic HTTP Status Code Check
    if response.status_code != expected_status:
        validation_errors.append(
            f"Status mismatch: expected {expected_status}, got {response.status_code}"
        )

    # 2. Parse JSON Body Safely
    try:
        body = response.json()
    except ValueError:
        body = response.text

    # 3. Deterministic JSON Schema Validation
    expected_schema = response_schemas.get(str(response.status_code))
    if expected_schema and isinstance(body, dict):
        try:
            validate(instance=body, schema=expected_schema)
        except ValidationError as err:
            validation_errors.append(f"Schema violation at '{err.json_path}': {err.message}")

    return {
        "test_id": test_case["test_id"],
        "endpoint": test_case["endpoint"],
        "method": method,
        "category": test_case.get("category", "unknown"),
        "passed": len(validation_errors) == 0,
        "expected_status": expected_status,
        "actual_status": response.status_code,
        "latency_ms": latency_ms,
        "response_body": body,
        "validation_errors": validation_errors,
    }


def run_all_tests(base_url: str, test_cases: list[dict]) -> list[dict]:
    """Helper used by Streamlit (app.py) to run all cases and collect results."""
    return [execute_and_validate(base_url, tc) for tc in test_cases]


# --- Pytest Parameterized Test Runner (CLI Execution) ---
TEST_CASES = load_test_cases()


@pytest.mark.parametrize(
    "test_case",
    TEST_CASES,
    ids=[tc["test_id"] for tc in TEST_CASES],
)
def test_api_endpoints(test_case: dict):
    """Dynamically executes every test case loaded from generated_tests.json."""
    result = execute_and_validate(DEFAULT_BASE_URL, test_case)
    assert result["passed"], (
        f"[{result['test_id']}] Failed: {'; '.join(result['validation_errors'])}"
    )