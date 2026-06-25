"""Drug Resolver agent — normalizes user-provided drug names to graph entities.

Maps free-text or brand/generic drug names to canonical identifiers in the
knowledge graph, handling aliases, misspellings, and ambiguous names.
"""

from __future__ import annotations

from typing import Any

from backend.agents.llm import LLMClient, create_llm_client

_EXTRACT_DRUGS_TOOL: dict[str, Any] = {
    "name": "extract_drug_mentions",
    "description": (
        "Report every medication mentioned in the patient's free-text input. "
        "Resolve common brand names to generic (INN) names when confident."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "mentions": {
                "type": "array",
                "description": "All distinct medication mentions found in the text.",
                "items": {
                    "type": "object",
                    "properties": {
                        "original_text": {
                            "type": "string",
                            "description": (
                                "The exact phrase the patient used, copied verbatim "
                                "from the input."
                            ),
                        },
                        "generic_name": {
                            "type": "string",
                            "description": (
                                "Standard generic/INN drug name (e.g. Acetaminophen). "
                                "Leave empty when the mention is too vague to identify "
                                "a specific drug."
                            ),
                        },
                        "is_vague": {
                            "type": "boolean",
                            "description": (
                                "True for colloquial or category references without a "
                                "specific drug name (e.g. 'my blood pressure pill', "
                                "'a statin')."
                            ),
                        },
                    },
                    "required": ["original_text", "generic_name", "is_vague"],
                },
            },
        },
        "required": ["mentions"],
    },
}

_SYSTEM_PROMPT = """\
You are a clinical NLP assistant for a drug interaction checker.

Given patient free-text describing their medications, extract every drug mention.

Rules:
- Resolve well-known brand names to generic names (e.g. Tylenol → Acetaminophen,
  Advil → Ibuprofen, Lipitor → Atorvastatin, Plavix → Clopidogrel).
- Mark colloquial or category-only references as vague (is_vague=true) and leave
  generic_name empty (e.g. "my blood pressure pill", "a sleeping pill").
- When the patient gives a specific generic or brand name, set is_vague=false and
  fill generic_name with the best generic equivalent.
- Do not invent medications that are not mentioned.
- Do not guess a specific drug when the text is ambiguous — mark it vague instead.
- Always call the extract_drug_mentions tool with your findings.
"""


class DrugResolverAgent:
    """Resolve free-text medication mentions to drugs in the knowledge graph."""

    def __init__(self, llm: LLMClient | None = None) -> None:
        """Initialize the agent.

        Args:
            llm: Optional LLM client (for testing). When omitted, uses
                :func:`backend.agents.llm.create_llm_client` from env config.
        """
        self._llm = llm or create_llm_client()

    def _extract_mentions(self, user_text: str) -> list[dict[str, Any]]:
        """Call the LLM with tool use to extract structured drug mentions."""
        result = self._llm.call_tool(
            system=_SYSTEM_PROMPT,
            user_message=user_text,
            tool=_EXTRACT_DRUGS_TOOL,
            max_tokens=1024,
        )
        return result.get("mentions", [])

    @staticmethod
    def _match_known_drug(name: str, known_drugs: list[str]) -> str | None:
        """Return the canonical graph drug name if *name* matches, else None."""
        normalized = name.strip().lower()
        if not normalized:
            return None

        for known in known_drugs:
            if known.lower() == normalized:
                return known

        return None

    @staticmethod
    def _clarifying_question(mention: dict[str, Any]) -> str:
        """Build a clarifying question for an unresolved mention."""
        original = mention.get("original_text", "that medication")
        generic = mention.get("generic_name", "").strip()

        if mention.get("is_vague") or not generic:
            return (
                f'You mentioned "{original}" — could you provide the specific '
                "medication name (brand or generic)?"
            )

        return (
            f'We could not find "{generic}" in our drug database. Could you '
            "confirm the exact medication name or spelling?"
        )

    def resolve(self, user_text: str, known_drugs: list[str]) -> dict:
        """Extract and resolve drug names from patient free-text.

        Uses Claude with tool use to extract mentions and map brand names to
        generics, then cross-references against *known_drugs* from the graph.
        Unmatched or vague mentions are returned with clarifying questions
        rather than guessed.

        Args:
            user_text: Raw patient input (e.g. "I take Tylenol and lisinopril").
            known_drugs: Canonical drug names present in the knowledge graph.

        Returns:
            Dict with keys:

            - ``resolved_drugs`` — matched canonical names from *known_drugs*
            - ``unresolved_mentions`` — list of dicts with ``mention`` and
              ``clarifying_question`` for each unmatched reference
            - ``needs_clarification`` — True when any mention could not be resolved
        """
        mentions = self._extract_mentions(user_text)

        resolved_drugs: list[str] = []
        unresolved_mentions: list[dict[str, str]] = []
        seen_resolved: set[str] = set()

        for mention in mentions:
            generic_name = mention.get("generic_name", "").strip()
            is_vague = mention.get("is_vague", False)

            if is_vague or not generic_name:
                unresolved_mentions.append(
                    {
                        "mention": mention.get("original_text", ""),
                        "clarifying_question": self._clarifying_question(mention),
                    }
                )
                continue

            matched = self._match_known_drug(generic_name, known_drugs)
            if matched is not None:
                if matched not in seen_resolved:
                    resolved_drugs.append(matched)
                    seen_resolved.add(matched)
            else:
                unresolved_mentions.append(
                    {
                        "mention": mention.get("original_text", generic_name),
                        "clarifying_question": self._clarifying_question(mention),
                    }
                )

        return {
            "resolved_drugs": resolved_drugs,
            "unresolved_mentions": unresolved_mentions,
            "needs_clarification": len(unresolved_mentions) > 0,
        }


def resolve_drug_name(raw_name: str, graph: object) -> dict | None:
    """Resolve a single drug name to a canonical graph entity.

    Args:
        raw_name: User-provided drug name (brand, generic, or colloquial).
        graph: The knowledge graph for entity lookup.

    Returns:
        Resolved entity with canonical ID and metadata, or None if unresolved.
    """
    pass


def resolve_drug_list(raw_names: list[str], graph: object) -> list[dict]:
    """Resolve a list of drug names to canonical graph entities.

    Args:
        raw_names: List of user-provided drug names.
        graph: The knowledge graph for entity lookup.

    Returns:
        List of resolved entities; unresolved names are flagged for clarification.
    """
    pass


def suggest_alternatives(unresolved_name: str, graph: object, top_k: int = 5) -> list[str]:
    """Suggest close matches for an unresolved drug name.

    Args:
        unresolved_name: Drug name that could not be matched.
        graph: The knowledge graph for fuzzy lookup.
        top_k: Maximum number of suggestions to return.

    Returns:
        List of candidate drug names ranked by similarity.
    """
    pass
