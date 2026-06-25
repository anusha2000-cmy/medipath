"""Explanation agent — generates human-readable interaction summaries.

Produces clear, evidence-grounded explanations of drug interactions for
patients and clinicians, citing graph paths and clinical significance.
"""

from __future__ import annotations

from typing import Any

from backend.agents.llm import LLMClient, create_llm_client

from backend.graph.retriever import PathStep

_EXPLAIN_PATTERNS_TOOL: dict[str, Any] = {
    "name": "write_interaction_explanations",
    "description": (
        "Write plain-language explanations for each drug interaction pattern."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "explanations": {
                "type": "array",
                "description": "One explanation per input pattern, in order.",
                "items": {
                    "type": "object",
                    "properties": {
                        "pattern_index": {
                            "type": "integer",
                            "description": "Zero-based index matching the input list.",
                        },
                        "explanation": {
                            "type": "string",
                            "description": (
                                "2-3 sentence explanation grounded in the graph path."
                            ),
                        },
                    },
                    "required": ["pattern_index", "explanation"],
                },
            },
        },
        "required": ["explanations"],
    },
}

_SYSTEM_PROMPT = """\
You are a medical communication assistant for a drug interaction checker.

Your job is to explain discovered drug interaction patterns in clear language.

Rules:
- Be accurate and faithful to the provided graph path and pattern_type.
  Every explanation MUST explicitly reference the mechanism from the path
  (e.g. "via CYP3A4 inhibition", "through a shared increased bleeding risk
  pathway") so the explanation stays traceable to graph evidence.
- Default to plain English suitable for a layperson (avoid jargon). If a
  pattern includes "clinical_audience": true, you may use professional
  terminology while remaining clear.
- Write exactly 2-3 sentences per explanation.
- Do NOT give direct medical advice (no "stop taking", "switch to", dose
  changes, or treatment recommendations). Instead, note the potential concern
  and advise consulting a doctor or pharmacist for personalized guidance.
- Reflect the assigned clinical_severity level in tone (more urgent for HIGH,
  more reassuring for LOW) without being alarmist.
- Only explain what the graph evidence supports; do not invent interactions.

Always call write_interaction_explanations with one entry per pattern.
"""

_EXPLAIN_COMBINED_TOOL: dict[str, Any] = {
    "name": "write_combined_interaction_report",
    "description": (
        "Write one unified plain-language report covering every interaction found."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "explanation": {
                "type": "string",
                "description": (
                    "A single cohesive explanation (4-8 sentences) covering ALL "
                    "drug pairs and mechanisms listed in the input. Name each "
                    "relevant drug and cite the graph mechanisms."
                ),
            },
            "overall_severity": {
                "type": "string",
                "enum": ["HIGH", "MODERATE", "LOW"],
                "description": "Highest severity across the interaction set.",
            },
        },
        "required": ["explanation", "overall_severity"],
    },
}

_COMBINED_SYSTEM_PROMPT = """\
You are a medical communication assistant for a drug interaction checker.

Write ONE unified explanation covering the patient's full medication list and
ALL discovered interaction pairs and patterns together.

Rules:
- Mention every significant drug pair and shared mechanism from the input.
- Explicitly reference graph pathways (e.g. shared bleeding risk, CYP3A4 inhibition).
- Use plain English suitable for a layperson.
- Write 4-8 sentences as one cohesive paragraph (not a bullet list).
- Do NOT give direct medical advice. Advise consulting a doctor or pharmacist.
- Only describe interactions supported by the provided graph evidence.
- Set overall_severity to the highest severity among the input patterns.

Always call write_combined_interaction_report.
"""


class ExplanationAgent:
    """Generate layperson-friendly explanations for triaged interaction patterns."""

    def __init__(self, llm: LLMClient | None = None) -> None:
        """Initialize the agent.

        Args:
            llm: Optional LLM client (for testing). When omitted, uses
                :func:`backend.agents.llm.create_llm_client` from env config.
        """
        self._llm = llm or create_llm_client()

    @staticmethod
    def _display_node(node_id: str) -> str:
        """Render a graph node ID as a readable label."""
        if ":" in node_id:
            _, name = node_id.split(":", 1)
            return name.replace("_", " ")
        return node_id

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
    def _pattern_summary(cls, patterns: list[dict]) -> list[dict[str, Any]]:
        """Build a JSON-serializable summary of patterns for Claude."""
        summaries: list[dict[str, Any]] = []

        for index, pattern in enumerate(patterns):
            summary: dict[str, Any] = {
                "pattern_index": index,
                "pattern_type": pattern.get("pattern_type", ""),
                "path_description": cls._format_path(pattern.get("path", [])),
                "clinical_severity": pattern.get("clinical_severity", ""),
                "severity_score": pattern.get("severity_score", 0.0),
                "edge_pattern": list(pattern.get("edge_pattern", ())),
                "support": pattern.get("support", 1),
            }

            if pattern.get("rationale"):
                summary["rationale"] = pattern["rationale"]

            if pattern.get("clinical_audience"):
                summary["clinical_audience"] = True

            if pattern.get("verification_issues"):
                summary["verification_issues"] = pattern["verification_issues"]

            summaries.append(summary)

        return summaries

    def _generate_explanations(
        self,
        pattern_summaries: list[dict[str, Any]],
    ) -> list[dict]:
        """Call Claude with tool use to produce structured explanations."""
        user_content = (
            "Write an explanation for each interaction pattern:\n\n"
            f"{pattern_summaries}"
        )
        if any(item.get("verification_issues") for item in pattern_summaries):
            user_content += (
                "\n\nSome patterns failed verification. Address each "
                "pattern's verification_issues and rewrite the explanation "
                "to stay strictly faithful to path_description and path_steps."
            )

        result = self._llm.call_tool(
            system=_SYSTEM_PROMPT,
            user_message=user_content,
            tool=_EXPLAIN_PATTERNS_TOOL,
            max_tokens=2048,
        )
        return result.get("explanations", [])

    def explain(self, patterns: list[dict]) -> list[dict]:
        """Generate plain-English explanations for triaged interaction patterns.

        Each returned pattern is a copy of the input annotated with an
        ``explanation`` field grounded in the underlying graph path.

        Args:
            patterns: Significant, triaged patterns from
                :class:`backend.agents.severity_triage.SeverityTriageAgent`.

        Returns:
            Patterns with an added ``explanation`` string on each entry.
        """
        if not patterns:
            return []

        explanations = self._generate_explanations(self._pattern_summary(patterns))
        explanation_by_index = {
            item["pattern_index"]: item.get("explanation", "")
            for item in explanations
        }

        annotated: list[dict] = []
        for index, pattern in enumerate(patterns):
            enriched = {
                **pattern,
                "explanation": explanation_by_index.get(index, ""),
            }
            annotated.append(enriched)

        return annotated

    @classmethod
    def _combined_payload(
        cls,
        patterns: list[dict],
        pair_patterns: list[dict],
        resolved_drugs: list[str],
    ) -> dict[str, Any]:
        """Build payload for a unified multi-interaction explanation."""
        interaction_pairs: list[dict[str, Any]] = []

        for pair in pair_patterns:
            path = pair.get("path", [])
            interaction_pairs.append(
                {
                    "drugs": pair.get("drugs", []),
                    "pattern_type": pair.get("pattern_type", ""),
                    "clinical_severity": pair.get("clinical_severity", ""),
                    "path_description": cls._format_path(path),
                    "path_steps": [
                        {
                            "source": cls._display_node(source),
                            "edge_type": edge_type,
                            "target": cls._display_node(target),
                        }
                        for source, edge_type, target in path
                    ],
                }
            )

        payload: dict[str, Any] = {
            "resolved_drugs": resolved_drugs,
            "patterns": cls._pattern_summary(patterns),
            "interaction_pairs": interaction_pairs,
        }

        if pair_patterns and pair_patterns[0].get("verification_issues"):
            payload["verification_issues"] = pair_patterns[0]["verification_issues"]

        return payload

    def explain_combined(
        self,
        patterns: list[dict],
        pair_patterns: list[dict],
        resolved_drugs: list[str],
    ) -> dict[str, Any]:
        """Generate one unified explanation covering all interaction pairs."""
        if not pair_patterns:
            return {"explanation": "", "overall_severity": "LOW"}

        payload = self._combined_payload(patterns, pair_patterns, resolved_drugs)
        user_content = (
            "Write a unified explanation for this full interaction report:\n\n"
            f"{payload}"
        )

        result = self._llm.call_tool(
            system=_COMBINED_SYSTEM_PROMPT,
            user_message=user_content,
            tool=_EXPLAIN_COMBINED_TOOL,
            max_tokens=2048,
        )

        return {
            "explanation": result.get("explanation", ""),
            "overall_severity": result.get("overall_severity", "LOW"),
        }


def generate_interaction_summary(
    interaction: dict,
    graph_context: str,
) -> str:
    """Generate a plain-language summary of a single interaction.

    Args:
        interaction: Annotated interaction record with severity and mechanism.
        graph_context: Retrieved graph context from the retriever.

    Returns:
        Human-readable explanation of the interaction and its implications.
    """
    pass


def generate_full_report(
    triaged_interactions: list[dict],
    graph_context: str,
    drug_list: list[str],
) -> dict:
    """Generate a comprehensive interaction report for a medication list.

    Args:
        triaged_interactions: Severity-triaged interaction set.
        graph_context: Retrieved graph context.
        drug_list: User's medication list (resolved names).

    Returns:
        Structured report with summaries, recommendations, and citations.
    """
    pass


def format_for_patient(report: dict) -> str:
    """Adapt the clinical report into patient-friendly language.

    Args:
        report: Full interaction report from generate_full_report.

    Returns:
        Simplified explanation suitable for non-clinical audiences.
    """
    pass
