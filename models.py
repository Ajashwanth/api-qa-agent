from typing import Literal
from pydantic import BaseModel, Field


class GeneratedTestCase(BaseModel):
    test_id: str = Field(..., description="Unique UPPER_CASE test ID, e.g., TC_01_POS_CREATE_USER")
    endpoint: str = Field(..., description="API route path, e.g., /users")
    method: Literal["GET", "POST", "PUT", "DELETE", "PATCH"]
    category: Literal["positive", "negative", "edge"]
    description: str = Field(..., description="Short explanation of what this test case verifies")
    query_params_json: str = Field(
        default="{}",
        description="Valid JSON string representing query parameters object, e.g., '{}'",
    )
    payload_json: str = Field(
        default="{}",
        description="Valid JSON string representing the request body object, e.g., '{\"username\": \"jessie\", \"age\": 22}'",
    )
    expected_status: int = Field(..., description="Expected HTTP status code based on OpenAPI contract")


class TestSuitePlan(BaseModel):
    test_cases: list[GeneratedTestCase]


class FailureDiagnostic(BaseModel):
    test_id: str
    root_cause: str = Field(..., description="Plain-English explanation of why the API failed")
    recommendation: str = Field(..., description="Actionable backend or schema fix recommendation")


class DiagnosticsReport(BaseModel):
    diagnostics: list[FailureDiagnostic]