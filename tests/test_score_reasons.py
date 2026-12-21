"""The reasons behind a career-ops score come from its report: missing/partial requirements
(most important first) and the main risk, never from the archived JD."""

from autoapply.careerops import score_reasons

REPORT = """# Evaluation: Acme — Senior Engineer
**URL:** https://jobs.example.com/1
**Score:** 2.1

## Requirements & Evidence Matrix

| Requirement | Importance | Match | CV Evidence / Gap |
|-------------|------------|-------|-------------------|
| Java and Spring Boot | High | ✅ Strong | Six years of Java |
| Browser internals | High | ❌ Missing | No front-end work in the CV. |
| TLS fingerprinting | Medium | ⚠️ Partial | mTLS only |
| Open-source work | Nice-to-have | ❌ Missing | None listed. |

## Strengths & Risks
- **Key Strengths:** Backend depth.
- **Risks & Mitigation:** The core client-side skills are absent.

## Job Description (archived verbatim)
| Requirement in JD | High | ❌ Missing | must not be quoted |
"""


def test_reasons_come_from_the_matrix_and_risks(tmp_path):
    f = tmp_path / "001-acme.md"
    f.write_text(REPORT)
    why = score_reasons(f)
    assert why[0] == "Missing (High): Browser internals - No front-end work in the CV."
    assert why[1].startswith("Partial (Medium): TLS fingerprinting")
    assert why[2].startswith("Missing (Nice-to-have): Open-source work")
    assert why[-1] == "Risk: The core client-side skills are absent."
    assert not any("Java" in w or "must not be quoted" in w for w in why)


def test_no_report_no_reasons(tmp_path):
    assert score_reasons(tmp_path / "missing.md") == []
