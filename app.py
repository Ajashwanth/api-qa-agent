import json
from datetime import datetime
import streamlit as st
from spec_parser import load_openapi_spec, extract_endpoints
from ai_generator import generate_test_cases_from_endpoints, explain_failures
from executor_validator import run_all_tests

st.set_page_config(page_title="AI API QA Agent", layout="wide")
st.title("AI API Testing & Quality Assurance Agent")
st.caption("Gemini Test Synthesis + Deterministic HTTPX & JSON Schema Validation")

# --- Sidebar Configuration ---
with st.sidebar:
    st.header("1. Target API Configuration")
    base_url = st.text_input("Base URL (for live execution)", value="http://127.0.0.1:8000")
    input_mode = st.radio(
        "OpenAPI Spec Source",
        ["Fetch from Base URL (/openapi.json)", "Upload Spec File (.json/.yaml)"],
    )

    uploaded_file = None
    if input_mode == "Upload Spec File (.json/.yaml)":
        uploaded_file = st.file_uploader("Upload OpenAPI Spec", type=["json", "yaml", "yml"])

    allowed_methods = st.multiselect(
        "HTTP Methods to Test",
        options=["GET", "POST", "PUT", "PATCH", "DELETE"],
        default=["GET", "POST"],
    )

    discover_btn = st.button("Discover Endpoints", width="stretch")

# --- Session State ---
for key in ("endpoints", "test_cases", "results", "diagnostics"):
    if key not in st.session_state:
        st.session_state[key] = [] if key != "diagnostics" else {}

# --- Step 1: Discover Endpoints ---
if discover_btn:
    try:
        if input_mode == "Upload Spec File (.json/.yaml)" and uploaded_file is not None:
            temp_path = f"_uploaded_{uploaded_file.name}"
            with open(temp_path, "wb") as f:
                f.write(uploaded_file.getbuffer())
            spec = load_openapi_spec(temp_path)
        else:
            spec = load_openapi_spec(base_url)

        all_eps = extract_endpoints(spec)
        st.session_state.endpoints = [
            ep for ep in all_eps if ep["method"].upper() in allowed_methods
        ]
        st.session_state.test_cases = []
        st.session_state.results = []
        st.session_state.diagnostics = {}
        st.success(f"Discovered {len(st.session_state.endpoints)} endpoint(s).")
    except Exception as exc:
        st.error(f"Failed to load OpenAPI spec: {exc}")

if st.session_state.endpoints:
    st.subheader("Discovered API Endpoints")
    st.dataframe(
        [
            {"Method": ep["method"], "Path": ep["path"], "Summary": ep["summary"]}
            for ep in st.session_state.endpoints
        ],
        width="stretch",
    )

    # --- Step 2: Generate Test Cases via Gemini ---
    if st.button("2. Generate AI Test Cases (Gemini)", type="primary"):
        with st.spinner("Gemini is designing positive, negative, and edge test cases..."):
            try:
                cases = generate_test_cases_from_endpoints(st.session_state.endpoints)
                st.session_state.test_cases = cases
                with open("generated_tests.json", "w", encoding="utf-8") as f:
                    json.dump(cases, f, indent=2)
                st.success(f"Generated {len(cases)} test cases and saved to generated_tests.json.")
            except Exception as exc:
                st.error(f"Gemini generation error: {exc}")

if st.session_state.test_cases:
    st.subheader("Generated Test Suite")
    st.dataframe(
        [
            {
                "Test ID": tc["test_id"],
                "Category": tc["category"],
                "Method": tc["method"],
                "Endpoint": tc["endpoint"],
                "Expected Status": tc["expected_status"],
                "Payload": json.dumps(tc.get("payload", {})),
            }
            for tc in st.session_state.test_cases
        ],
        width="stretch",
    )

    # --- Step 3: Execute Deterministically & Explain Failures ---
    if st.button("3. Execute Tests & Validate Responses", type="primary"):
        with st.spinner("Running deterministic HTTPX requests & JSON schema checks..."):
            results = run_all_tests(base_url, st.session_state.test_cases)
            st.session_state.results = results

            failed = [r for r in results if not r["passed"]]
            if failed:
                with st.spinner("Analyzing failures with Gemini..."):
                    try:
                        st.session_state.diagnostics = explain_failures(failed)
                    except Exception as exc:
                        st.warning(f"Could not generate AI diagnostics: {exc}")
            else:
                st.session_state.diagnostics = {}

# --- Step 4: Structured QA Report ---
if st.session_state.results:
    st.divider()
    st.subheader("Quality Assurance Execution Report")

    results = st.session_state.results
    total = len(results)
    passed_count = sum(1 for r in results if r["passed"])
    failed_count = total - passed_count
    avg_latency = round(sum(r["latency_ms"] for r in results) / total, 2) if total else 0.0

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Tests", total)
    c2.metric("Passed", passed_count)
    c3.metric("Failed", failed_count)
    c4.metric("Avg Latency (ms)", avg_latency)

    st.dataframe(
        [
            {
                "Status": "PASS" if r["passed"] else "FAIL",
                "Test ID": r["test_id"],
                "Category": r["category"],
                "Expected": r["expected_status"],
                "Actual": r["actual_status"],
                "Latency (ms)": r["latency_ms"],
                "Errors": "; ".join(r["validation_errors"]) or "None",
            }
            for r in results
        ],
        width="stretch",
    )

    # Failure Explanations & Recommendations
    failed_results = [r for r in results if not r["passed"]]
    if failed_results:
        st.subheader("Failure Diagnostics & Recommendations")
        for r in failed_results:
            diag = st.session_state.diagnostics.get(r["test_id"], {})
            with st.expander(f"FAILED: {r['test_id']} ({r['method']} {r['endpoint']})", expanded=True):
                st.write(f"**Validation Errors:** {', '.join(r['validation_errors'])}")
                st.write(f"**Response Body:** `{r['response_body']}`")
                if diag:
                    st.info(f"**Root Cause:** {diag.get('root_cause', '')}")
                    st.success(f"**Recommendation:** {diag.get('recommendation', '')}")

    # Export Markdown & JSON Reports
    md_lines = [
        f"# API QA Test Report ({datetime.now().strftime('%Y-%m-%d %H:%M')})",
        f"- **Target:** `{base_url}`",
        f"- **Summary:** {passed_count}/{total} Passed | {failed_count} Failed | Avg Latency: {avg_latency} ms\n",
        "## Test Results",
    ]
    for r in results:
        status_label = "PASS" if r["passed"] else "FAIL"
        md_lines.append(
            f"- **[{status_label}] {r['test_id']}** (`{r['method']} {r['endpoint']}`): Expected `{r['expected_status']}`, Got `{r['actual_status']}`"
        )
        if not r["passed"]:
            diag = st.session_state.diagnostics.get(r["test_id"], {})
            md_lines.append(f"  - Errors: {', '.join(r['validation_errors'])}")
            if diag:
                md_lines.append(f"  - Root Cause: {diag.get('root_cause', '')}")
                md_lines.append(f"  - Fix Recommendation: {diag.get('recommendation', '')}")

    col_dl1, col_dl2 = st.columns(2)
    col_dl1.download_button(
        "Download Markdown Report (.md)",
        data="\n".join(md_lines),
        file_name="api_qa_report.md",
        mime="text/markdown",
    )
    col_dl2.download_button(
        "Download JSON Report (.json)",
        data=json.dumps({"results": results, "diagnostics": st.session_state.diagnostics}, indent=2),
        file_name="api_qa_report.json",
        mime="application/json",
    )