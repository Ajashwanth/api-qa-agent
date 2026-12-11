from unittest.mock import patch, MagicMock
from spec_parser import extract_endpoints
from executor_validator import execute_and_validate


def test_resolve_ref_and_extract_endpoints():
    sample_spec = {
        "openapi": "3.1.0",
        "paths": {
            "/items": {
                "post": {
                    "summary": "Create Item",
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/ItemIn"}
                            }
                        }
                    },
                    "responses": {
                        "201": {
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/ItemOut"}
                                }
                            }
                        }
                    },
                }
            }
        },
        "components": {
            "schemas": {
                "ItemIn": {"type": "object", "properties": {"name": {"type": "string"}}},
                "ItemOut": {"type": "object", "required": ["id"], "properties": {"id": {"type": "integer"}}},
            }
        },
    }

    endpoints = extract_endpoints(sample_spec)
    assert len(endpoints) == 1
    assert endpoints[0]["method"] == "POST"
    assert endpoints[0]["path"] == "/items"
    assert "name" in endpoints[0]["request_schema"]["properties"]
    assert "id" in endpoints[0]["response_schemas"]["201"]["properties"]


@patch("executor_validator.httpx.Client")
def test_execute_and_validate_schema_mismatch(mock_client_cls):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"id": "not-an-integer"}

    mock_client = MagicMock()
    mock_client.__enter__.return_value.request.return_value = mock_response
    mock_client_cls.return_value = mock_client

    test_case = {
        "test_id": "TC_UNIT_SCHEMA_FAIL",
        "endpoint": "/items",
        "method": "POST",
        "category": "positive",
        "expected_status": 200,
        "response_schemas": {
            "200": {
                "type": "object",
                "required": ["id"],
                "properties": {"id": {"type": "integer"}},
            }
        },
    }

    result = execute_and_validate("http://127.0.0.1:8000", test_case)
    assert result["passed"] is False
    assert any("Schema violation" in err for err in result["validation_errors"])