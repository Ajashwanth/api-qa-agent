import json
import os
from dotenv import load_dotenv
from google import genai
from google.genai import types
from models import TestSuitePlan, DiagnosticsReport

load_dotenv()

MODEL_NAME = "gemini-3.5-flash-lite"


def _get_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY not found in environment or .env file.")
    return genai.Client(api_key=api_key)


def _safe_json_loads(raw: str) -> dict:
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def generate_test_cases_from_endpoints(endpoints: list[dict]) -> list[dict]:
    """
    Uses Gemini structured outputs to generate positive, negative, and edge-case
    test scenarios for discovered OpenAPI endpoints.
    """
    if not endpoints:
        return []

    client = _get_client()
    prompt = f"""
You are a senior QA automation engineer. Analyze the following OpenAPI endpoint definitions
and generate comprehensive API test cases covering:
1. 'positive': valid payloads/params that satisfy all constraints.
2. 'negative': missing required fields, wrong data types, or boundary violations (expecting 400 or 422).
3. 'edge': zero values, empty strings, extreme numbers, or special characters.

Return query_params_json and payload_json as valid JSON object strings (e.g. '{{}}' or '{{"username": "jessie", "age": 22}}').

Endpoints specification:
{endpoints}
"""
    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=TestSuitePlan,
            temperature=0.2,
        ),
    )

    plan = TestSuitePlan.model_validate_json(response.text)

    schema_lookup = {
        (ep["path"], ep["method"].upper()): ep.get("response_schemas", {})
        for ep in endpoints
    }

    enriched_cases = []
    for tc in plan.test_cases:
        enriched_cases.append({
            "test_id": tc.test_id,
            "endpoint": tc.endpoint,
            "method": tc.method,
            "category": tc.category,
            "description": tc.description,
            "query_params": _safe_json_loads(tc.query_params_json),
            "payload": _safe_json_loads(tc.payload_json),
            "expected_status": tc.expected_status,
            "response_schemas": schema_lookup.get((tc.endpoint, tc.method.upper()), {}),
        })

    return enriched_cases


def explain_failures(failed_results: list[dict]) -> dict[str, dict]:
    """
    Uses Gemini to analyze deterministically failed test results and return
    plain-English root causes and actionable fix recommendations keyed by test_id.
    """
    if not failed_results:
        return {}

    client = _get_client()
    prompt = f"""
You are a backend debugging & QA specialist. Analyze these failed API test executions
and provide a clear root-cause explanation and concrete code/schema fix recommendation for each.

Failed test results:
{failed_results}
"""
    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=DiagnosticsReport,
            temperature=0.2,
        ),
    )

    report = DiagnosticsReport.model_validate_json(response.text)
    return {
        item.test_id: {
            "root_cause": item.root_cause,
            "recommendation": item.recommendation,
        }
        for item in report.diagnostics
    }