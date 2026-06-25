"""Severity Triage agent — assesses clinical risk of discovered interactions.

Assigns severity levels (minor, moderate, major, contraindicated) based on
graph evidence, interaction type, and established clinical guidelines.
"""

from __future__ import annotations

from typing import Any

from backend.agents.llm import LLMClient, create_llm_client

from backend.graph.retriever import PathStep

_SEVERITY_ORDER: dict[str, int] = {
    "HIGH": 0,
    "MODERATE": 1,
    "LOW": 2,
    "NEGLIGIBLE": 3,
}

_SIGNIFICANT_SEVERITIES = frozenset({"HIGH", "MODERATE", "LOW"})

_MAX_TRAVERSAL_DEPTH = 6
_MIN_SIGNIFICANT_PATTERNS = 2

_CLASSIFY_PATTERNS_TOOL: dict[str, Any] = {
    "name": "classify_interaction_patterns",
    "description": (
        "Assign a clinical severity label to each mined drug-interaction pattern."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "assessments": {
                "type": "array",
                "description": "One assessment per input pattern, in order.",
                "items": {
                    "type": "object",
                    "properties": {
                        "pattern_index": {
                            "type": "integer",
                            "description": "Zero-based index matching the input list.",
                        },
                        "clinical_severity": {
                            "type": "string",
                            "enum": ["HIGH", "MODERATE", "LOW", "NEGLIGIBLE"],
                            "description": (
                                "Clinical significance of the interaction mechanism."
                            ),
                        },
                        "rationale": {
                            "type": "string",
                            "description": (
                                "Brief clinical justification (1-2 sentences)."
                            ),
                        },
                    },
                    "required": [
                        "pattern_index",
                        "clinical_severity",
                        "rationale",
                    ],
                },
            },
        },
        "required": ["assessments"],
    },
}

_SYSTEM_PROMPT = """\
You are a clinical pharmacology assistant triaging drug-drug interaction patterns.

For each mined interaction pattern you receive:
- pattern_type: mechanistic motif (e.g. enzyme inhibition cascade)
- path_description: graph path connecting two drugs
- severity_score: rule-based score in [0, 1] from graph mining (higher = more concerning)
- edge_pattern: sequence of relationship types
- support: how many concrete paths share this motif

Assign each pattern a clinical_severity:
- HIGH — major or contraindicated risk (e.g. additive bleeding, QT prolongation,
  strong CYP inhibition of a narrow therapeutic index substrate)
- MODERATE — clinically meaningful interaction requiring monitoring or dose adjustment
- LOW — weak or theoretical interaction unlikely to change management
- NEGLIGIBLE — no meaningful clinical interaction; shared pathway with no expected effect

Use the severity_score as supporting evidence, not the sole determinant.
Consider mechanism plausibility and known high-risk effect endpoints.

Always call classify_interaction_patterns with one assessment per pattern.
"""


class SeverityTriageAgent:
    """Classify mined interaction patterns by clinical significance."""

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
            path = pattern.get("path", [])
            summaries.append(
                {
                    "pattern_index": index,
                    "pattern_type": pattern.get("pattern_type", ""),
                    "path_description": cls._format_path(path),
                    "severity_score": pattern.get("severity_score", 0.0),
                    "edge_pattern": list(pattern.get("edge_pattern", ())),
                    "support": pattern.get("support", 1),
                }
            )

        return summaries

    def _classify_patterns(self, pattern_summaries: list[dict[str, Any]]) -> list[dict]:
        """Call the LLM with tool use to classify each pattern's severity."""
        result = self._llm.call_tool(
            system=_SYSTEM_PROMPT,
            user_message=(
                "Classify the clinical severity of each interaction pattern:\n\n"
                f"{pattern_summaries}"
            ),
            tool=_CLASSIFY_PATTERNS_TOOL,
            max_tokens=2048,
        )
        return result.get("assessments", [])

    def triage(self, patterns: list[dict], depth_used: int) -> dict:
        """Classify patterns by clinical significance and filter negligible ones.

        Uses Claude to assign HIGH / MODERATE / LOW / NEGLIGIBLE labels, then
        drops NEGLIGIBLE patterns. When fewer than two significant patterns remain
        and traversal depth is below six, signals the pipeline to run a deeper
        graph walk.

        Args:
            patterns: Mined patterns from :class:`backend.graph.pattern_miner.PatternMiner`.
            depth_used: Hop depth used by the graph traversal agent for this pass.

        Returns:
            Dict with:

            - ``significant_patterns`` — triaged patterns ranked by severity,
              each annotated with ``clinical_severity`` and ``rationale``
            - ``request_deeper_traversal`` — True when results are sparse and
              depth can still be increased
        """
        if not patterns:
            return {
                "significant_patterns": [],
                "request_deeper_traversal": depth_used < _MAX_TRAVERSAL_DEPTH,
            }

        assessments = self._classify_patterns(self._pattern_summary(patterns))
        assessment_by_index = {
            item["pattern_index"]: item for item in assessments
        }

        triaged: list[dict] = []

        for index, pattern in enumerate(patterns):
            assessment = assessment_by_index.get(index)
            if assessment is None:
                continue

            severity = assessment.get("clinical_severity", "NEGLIGIBLE")
            if severity not in _SIGNIFICANT_SEVERITIES:
                continue

            enriched = {
                **pattern,
                "clinical_severity": severity,
                "rationale": assessment.get("rationale", ""),
            }
            triaged.append(enriched)

        triaged.sort(
            key=lambda entry: (
                _SEVERITY_ORDER.get(entry["clinical_severity"], 99),
                -entry.get("severity_score", 0.0),
                -entry.get("support", 0),
            )
        )

        request_deeper = (
            len(triaged) < _MIN_SIGNIFICANT_PATTERNS
            and depth_used < _MAX_TRAVERSAL_DEPTH
        )

        return {
            "significant_patterns": triaged,
            "request_deeper_traversal": request_deeper,
        }


def assess_interaction_severity(interaction: dict, graph: object) -> str:
    """Assign a severity level to a single interaction record.

    Args:
        interaction: Interaction record from graph traversal.
        graph: The knowledge graph for evidence lookup.

    Returns:
        Severity label: 'minor', 'moderate', 'major', or 'contraindicated'.
    """
    pass


def triage_interaction_set(interactions: list[dict], graph: object) -> list[dict]:
    """Triage a set of interactions and rank by clinical urgency.

    Args:
        interactions: List of discovered interactions.
        graph: The knowledge graph instance.

    Returns:
        Interactions annotated with severity and sorted by urgency.
    """
    pass


def flag_high_priority(interactions: list[dict]) -> list[dict]:
    """Filter interactions that require immediate clinical attention.

    Args:
        interactions: Triage-annotated interaction list.

    Returns:
        Subset of major or contraindicated interactions.
    """
    pass
