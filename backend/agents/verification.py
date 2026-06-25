"""Verification agent — validates agent outputs against graph evidence.

Cross-checks explanations and severity assessments for hallucinations,
unsupported claims, and consistency with retrieved graph subgraphs.
"""

from __future__ import annotations

from typing import Any

from backend.agents.explanation import ExplanationAgent
from backend.agents.llm import LLMClient, create_llm_client
from backend.graph.retriever import PathStep

_VERIFY_EXPLANATIONS_TOOL: dict[str, Any] = {
    "name": "verify_explanation_faithfulness",
    "description": (
        "Check whether each explanation faithfully describes its graph path."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "assessments": {
                "type": "array",
                "description": "One faithfulness check per input pattern, in order.",
                "items": {
                    "type": "object",
                    "properties": {
                        "pattern_index": {
                            "type": "integer",
                            "description": "Zero-based index matching the input list.",
                        },
                        "verified": {
                            "type": "boolean",
                            "description": (
                                "True only if every mechanistic claim in the "
                                "explanation is supported by the literal path data."
                            ),
                        },
                        "issues": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": (
                                "Specific mismatches or hallucinated details "
                                "when verified is false. Empty when verified."
                            ),
                        },
                    },
                    "required": ["pattern_index", "verified", "issues"],
                },
            },
        },
        "required": ["assessments"],
    },
}

_SYSTEM_PROMPT = """\
You are a strict faithfulness checker for drug interaction explanations.

Your ONLY job is to compare each explanation against the literal graph path
data provided. Do NOT use your own medical knowledge to judge whether the
interaction is clinically real — only whether the explanation accurately
describes what the path says.

For each pattern, check:
- Are the named drugs the ones appearing in the path steps?
- Are enzyme, protein, or effect names correctly identified?
- Are relationship directions correct (e.g. which drug INHIBITS vs is
  METABOLIZED_BY an enzyme)?
- Does the explanation claim any mechanism, entity, or direction NOT present
  in the path steps or path_description?

Mark verified=true only when the explanation is fully faithful to the path.
Mark verified=false for any mismatch, reversed relationship, wrong entity,
or invented detail not supported by the path.

When verified=false, list concrete issues so the explanation can be rewritten.

Always call verify_explanation_faithfulness with one assessment per pattern.
"""

_VERIFY_COMBINED_TOOL: dict[str, Any] = {
    "name": "verify_combined_explanation",
    "description": (
        "Check whether a unified explanation faithfully describes all graph paths."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "verified": {
                "type": "boolean",
                "description": (
                    "True only if the explanation is faithful to every path provided."
                ),
            },
            "issues": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Concrete mismatches when verified is false.",
            },
        },
        "required": ["verified", "issues"],
    },
}

_COMBINED_VERIFY_PROMPT = """\
You are a strict faithfulness checker for drug interaction reports.

Compare ONE unified explanation against ALL literal graph paths provided.
Do NOT use outside medical knowledge — only check faithfulness to the paths.

Mark verified=true only if every drug pair, mechanism, and direction in the
explanation is supported by at least one provided path, and the explanation
does not invent unsupported interactions.

When verified=false, list specific issues so the explanation can be rewritten.

Always call verify_combined_explanation.
"""


class VerificationAgent:
    """Verify explanations against graph paths and retry once on failure."""

    def __init__(
        self,
        llm: LLMClient | None = None,
        explanation_agent: ExplanationAgent | None = None,
    ) -> None:
        """Initialize the agent.

        Args:
            llm: Optional LLM client (for testing). When omitted, uses
                :func:`backend.agents.llm.create_llm_client` from env config.
            explanation_agent: Optional :class:`ExplanationAgent` used to
                regenerate explanations that fail verification.
        """
        self._llm = llm or create_llm_client()
        self._explanation_agent = explanation_agent or ExplanationAgent(llm=self._llm)

    @staticmethod
    def _display_node(node_id: str) -> str:
        """Render a graph node ID as a readable label."""
        if ":" in node_id:
            _, name = node_id.split(":", 1)
            return name.replace("_", " ")
        return node_id

    @classmethod
    def _literal_path_steps(cls, path: list[PathStep]) -> list[dict[str, str]]:
        """Serialize path steps for strict comparison."""
        return [
            {
                "source": cls._display_node(source),
                "edge_type": edge_type,
                "target": cls._display_node(target),
            }
            for source, edge_type, target in path
        ]

    @classmethod
    def _format_path(cls, path: list[PathStep]) -> str:
        """Render a path as a compact chain for the LLM prompt."""
        if not path:
            return ""

        parts = [cls._display_node(path[0][0])]
        for _, edge_type, target in path:
            parts.append(f"-[{edge_type}]-> {cls._display_node(target)}")
        return " ".join(parts)

    @classmethod
    def _verification_payload(cls, patterns: list[dict]) -> list[dict[str, Any]]:
        """Build the pattern payload sent to the verification model."""
        payload: list[dict[str, Any]] = []

        for index, pattern in enumerate(patterns):
            path = pattern.get("path", [])
            payload.append(
                {
                    "pattern_index": index,
                    "pattern_type": pattern.get("pattern_type", ""),
                    "path_description": cls._format_path(path),
                    "path_steps": cls._literal_path_steps(path),
                    "edge_pattern": list(pattern.get("edge_pattern", ())),
                    "explanation": pattern.get("explanation", ""),
                }
            )

        return payload

    def _run_verification_check(
        self,
        patterns: list[dict],
    ) -> list[dict[str, Any]]:
        """Call Claude to assess explanation faithfulness against path data."""
        payload = self._verification_payload(patterns)

        result = self._llm.call_tool(
            system=_SYSTEM_PROMPT,
            user_message=(
                "Verify each explanation against its literal graph path:\n\n"
                f"{payload}"
            ),
            tool=_VERIFY_EXPLANATIONS_TOOL,
            max_tokens=2048,
        )
        return result.get("assessments", [])

    @classmethod
    def _combined_verification_payload(
        cls,
        explanation: str,
        pair_patterns: list[dict],
        patterns: list[dict],
    ) -> dict[str, Any]:
        """Build payload for unified explanation verification."""
        return {
            "explanation": explanation,
            "patterns": [
                {
                    "pattern_type": pattern.get("pattern_type", ""),
                    "clinical_severity": pattern.get("clinical_severity", ""),
                    "support": pattern.get("support", 1),
                }
                for pattern in patterns
            ],
            "interaction_pairs": [
                {
                    "drugs": pair.get("drugs", []),
                    "pattern_type": pair.get("pattern_type", ""),
                    "path_description": cls._format_path(pair.get("path", [])),
                    "path_steps": cls._literal_path_steps(pair.get("path", [])),
                }
                for pair in pair_patterns
            ],
        }

    def verify_combined(
        self,
        explanation: str,
        patterns: list[dict],
        pair_patterns: list[dict],
        resolved_drugs: list[str],
    ) -> dict[str, Any]:
        """Verify a unified explanation against all interaction paths (1 retry)."""
        if not explanation or not pair_patterns:
            return {"verified": False, "issues": ["Missing explanation or paths."]}

        payload = self._combined_verification_payload(explanation, pair_patterns, patterns)

        def check(text: str) -> dict[str, Any]:
            result = self._llm.call_tool(
                system=_COMBINED_VERIFY_PROMPT,
                user_message=(
                    "Verify this unified explanation against all graph paths:\n\n"
                    f"{payload | {'explanation': text}}"
                ),
                tool=_VERIFY_COMBINED_TOOL,
                max_tokens=1024,
            )
            return {
                "verified": bool(result.get("verified", False)),
                "issues": result.get("issues", []),
            }

        assessment = check(explanation)
        if assessment["verified"]:
            return assessment

        retry_pairs = [
            {**pair, "verification_issues": assessment["issues"]}
            for pair in pair_patterns
        ]
        regenerated = self._explanation_agent.explain_combined(
            patterns,
            retry_pairs,
            resolved_drugs,
        )
        new_explanation = regenerated.get("explanation", explanation)
        reassessment = check(new_explanation)

        return {
            **reassessment,
            "explanation": new_explanation,
            "overall_severity": regenerated.get(
                "overall_severity",
                pair_patterns[0].get("clinical_severity", "LOW"),
            ),
        }

    def verify(self, patterns_with_explanations: list[dict]) -> list[dict]:
        """Verify explanations against graph paths, retrying once on failure.

        Compares each explanation to its literal path data using Claude.
        When a mismatch or hallucinated detail is found, requests
        :class:`ExplanationAgent` to regenerate that explanation once.

        Args:
            patterns_with_explanations: Patterns annotated with ``explanation``
                from :class:`backend.agents.explanation.ExplanationAgent`.

        Returns:
            Patterns with ``verified`` (bool) on each entry. Failed patterns
            after retry may include ``verification_issues``.
        """
        if not patterns_with_explanations:
            return []

        results = [dict(pattern) for pattern in patterns_with_explanations]
        assessments = self._run_verification_check(results)
        assessment_by_index = {item["pattern_index"]: item for item in assessments}

        retry_indices: list[int] = []
        retry_patterns: list[dict] = []

        for index, pattern in enumerate(results):
            assessment = assessment_by_index.get(index, {})
            if assessment.get("verified", False):
                pattern["verified"] = True
                continue

            issues = assessment.get("issues", [])
            retry_indices.append(index)
            retry_patterns.append(
                {
                    **pattern,
                    "verification_issues": issues,
                }
            )

        if retry_patterns:
            regenerated = self._explanation_agent.explain(retry_patterns)

            for index, regenerated_pattern in zip(retry_indices, regenerated):
                results[index]["explanation"] = regenerated_pattern["explanation"]
                results[index].pop("verification_issues", None)

            re_assessments = self._run_verification_check(
                [results[index] for index in retry_indices]
            )
            re_by_local_index = {
                item["pattern_index"]: item for item in re_assessments
            }

            for local_index, global_index in enumerate(retry_indices):
                assessment = re_by_local_index.get(local_index, {})
                verified = assessment.get("verified", False)
                results[global_index]["verified"] = verified

                if not verified:
                    issues = assessment.get("issues", [])
                    if issues:
                        results[global_index]["verification_issues"] = issues
                else:
                    results[global_index].pop("verification_issues", None)

        return results


def verify_explanation(
    explanation: str,
    graph_context: str,
    interaction: dict,
) -> dict:
    """Verify that an explanation is grounded in graph evidence.

    Args:
        explanation: Generated interaction explanation.
        graph_context: Retrieved graph context used for generation.
        interaction: The interaction record being explained.

    Returns:
        Verification result with pass/fail status and flagged issues.
    """
    pass


def verify_severity_assignment(
    interaction: dict,
    assigned_severity: str,
    graph: object,
) -> dict:
    """Verify that a severity assignment is supported by graph evidence.

    Args:
        interaction: Interaction record.
        assigned_severity: Severity label from the triage agent.
        graph: The knowledge graph instance.

    Returns:
        Verification result with confidence score and any discrepancies.
    """
    pass


def run_full_verification(
    report: dict,
    graph_context: str,
    graph: object,
) -> dict:
    """Run verification across all components of an interaction report.

    Args:
        report: Full report from the explanation agent.
        graph_context: Retrieved graph context.
        graph: The knowledge graph instance.

    Returns:
        Aggregated verification summary with per-section results.
    """
    pass
