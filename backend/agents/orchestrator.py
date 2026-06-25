"""MediPath pipeline orchestrator — wires agents into a single interaction check."""

from __future__ import annotations

import logging

import networkx as nx

from backend.agents.drug_resolver import DrugResolverAgent
from backend.agents.explanation import ExplanationAgent
from backend.agents.graph_traversal import (
    MAX_TRAVERSAL_DEPTH,
    INITIAL_TRAVERSAL_DEPTH,
    GraphTraversalAgent,
)
from backend.agents.llm import LLMClient, create_llm_client, get_llm_provider
from backend.agents.severity_triage import SeverityTriageAgent
from backend.agents.verification import VerificationAgent
from backend.graph.builder import NODE_DRUG, build_sample_graph
from backend.graph.pattern_miner import PatternMiner
from backend.graph.retriever import PathStep

logger = logging.getLogger(__name__)


class MediPathOrchestrator:
    """Run the full drug-interaction pipeline from free-text user input."""

    def __init__(
        self,
        graph: nx.DiGraph | None = None,
        drug_resolver: DrugResolverAgent | None = None,
        graph_traversal: GraphTraversalAgent | None = None,
        pattern_miner: PatternMiner | None = None,
        severity_triage: SeverityTriageAgent | None = None,
        explanation: ExplanationAgent | None = None,
        verification: VerificationAgent | None = None,
    ) -> None:
        """Initialize the orchestrator and its agents.

        Args:
            graph: Knowledge graph instance. Defaults to the sample graph.
            drug_resolver: Optional override for drug resolution.
            graph_traversal: Optional override for graph traversal.
            pattern_miner: Optional override for pattern mining.
            severity_triage: Optional override for severity triage.
            explanation: Optional override for explanation generation.
            verification: Optional override for explanation verification.
        """
        self.graph = graph or build_sample_graph()
        self.known_drugs = self._load_known_drugs()

        llm: LLMClient | None = None
        if (
            drug_resolver is None
            or severity_triage is None
            or explanation is None
            or verification is None
        ):
            llm = create_llm_client()
            logger.info("LLM provider: %s", get_llm_provider())

        self.drug_resolver = drug_resolver or DrugResolverAgent(llm=llm)
        self.graph_traversal = graph_traversal or GraphTraversalAgent(self.graph)
        self.pattern_miner = pattern_miner or PatternMiner(
            self.graph,
            max_hops=MAX_TRAVERSAL_DEPTH,
        )
        self.severity_triage = severity_triage or SeverityTriageAgent(llm=llm)
        self.explanation = explanation or ExplanationAgent(llm=llm)
        self.verification = verification or VerificationAgent(
            llm=llm,
            explanation_agent=self.explanation,
        )

    def _load_known_drugs(self) -> list[str]:
        """Return canonical drug names from the knowledge graph."""
        return sorted(
            data["name"]
            for _, data in self.graph.nodes(data=True)
            if data.get("node_type") == NODE_DRUG
        )

    @staticmethod
    def _display_node(node_id: str) -> str:
        """Render a graph node ID as a readable label."""
        if ":" in node_id:
            _, name = node_id.split(":", 1)
            return name.replace("_", " ")
        return node_id

    def _drugs_in_path(self, path: list[PathStep]) -> list[str]:
        """Extract the drug names involved in a path."""
        drugs: list[str] = []
        seen: set[str] = set()

        for source, _, target in path:
            for node_id in (source, target):
                if self.graph.nodes[node_id].get("node_type") != NODE_DRUG:
                    continue
                name = self.graph.nodes[node_id]["name"]
                if name not in seen:
                    drugs.append(name)
                    seen.add(name)

        return drugs

    @classmethod
    def _serialize_path(cls, path: list[PathStep]) -> list[dict[str, str]]:
        """Convert path steps to a JSON-serializable list."""
        return [
            {
                "source": cls._display_node(source),
                "edge_type": edge_type,
                "target": cls._display_node(target),
            }
            for source, edge_type, target in path
        ]

    @staticmethod
    def _merge_paths(
        existing: list[list[PathStep]],
        new_paths: list[list[PathStep]],
    ) -> list[list[PathStep]]:
        """Combine path lists, preserving order and dropping duplicates."""
        seen: set[tuple[PathStep, ...]] = {tuple(path) for path in existing}
        merged = list(existing)

        for path in new_paths:
            key = tuple(path)
            if key not in seen:
                merged.append(path)
                seen.add(key)

        return merged

    @staticmethod
    def _build_clarification_message(unresolved_mentions: list[dict]) -> str | None:
        """Combine clarifying questions into a single message."""
        if not unresolved_mentions:
            return None

        questions = [
            mention.get("clarifying_question", "")
            for mention in unresolved_mentions
            if mention.get("clarifying_question")
        ]
        if not questions:
            return None
        if len(questions) == 1:
            return questions[0]

        return "\n".join(f"- {question}" for question in questions)

    def _format_interaction_pairs(self, pair_patterns: list[dict]) -> list[dict]:
        """Map expanded pair patterns to a lightweight interaction list."""
        return [
            {
                "drugs": pair.get("drugs") or self._drugs_in_path(pair.get("path", [])),
                "severity": pair.get("clinical_severity", "LOW"),
                "pattern_type": pair.get("pattern_type", ""),
            }
            for pair in pair_patterns
        ]

    def _expand_pattern_instances(self, patterns: list[dict]) -> list[dict]:
        """Expand grouped patterns into one entry per concrete drug-pair path."""
        expanded: list[dict] = []

        for pattern in patterns:
            instances = pattern.get("instances") or [pattern.get("path", [])]
            seen_pairs: set[tuple[str, ...]] = set()

            for path in instances:
                if not path:
                    continue

                pair_key = tuple(sorted(self._drugs_in_path(path)))
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)

                expanded.append({**pattern, "path": path, "drugs": self._drugs_in_path(path)})

        return expanded

    def _empty_result(
        self,
        resolved_drugs: list[str],
        *,
        needs_clarification: bool = False,
        clarification_message: str | None = None,
    ) -> dict:
        return {
            "resolved_drugs": resolved_drugs,
            "interactions": [],
            "summary": None,
            "needs_clarification": needs_clarification,
            "clarification_message": clarification_message,
        }

    def run(self, user_text: str) -> dict:
        """Execute the full MediPath pipeline for a user query.

        Args:
            user_text: Raw patient medication description.

        Returns:
            Structured result ready for the API/UI with resolved drugs,
            verified interaction explanations, and optional clarification.
        """
        logger.info("Step 1/6: Resolving drugs from user input")
        resolution = self.drug_resolver.resolve(user_text, self.known_drugs)
        resolved_drugs = resolution["resolved_drugs"]
        logger.info(
            "DrugResolver -> resolved=%s unresolved=%d needs_clarification=%s",
            resolved_drugs,
            len(resolution.get("unresolved_mentions", [])),
            resolution.get("needs_clarification"),
        )

        if resolution.get("needs_clarification"):
            clarification_message = self._build_clarification_message(
                resolution.get("unresolved_mentions", [])
            )
            logger.info(
                "Pipeline halted: clarification required before interaction check"
            )
            return self._empty_result(
                resolved_drugs,
                needs_clarification=True,
                clarification_message=clarification_message,
            )

        if len(resolved_drugs) < 2:
            logger.info("Pipeline halted: fewer than two drugs resolved")
            return self._empty_result(
                resolved_drugs,
                clarification_message=(
                    "Please provide at least two medications to check for interactions."
                ),
            )

        logger.info(
            "Step 2/6: Graph traversal at depth=%d for drugs=%s",
            INITIAL_TRAVERSAL_DEPTH,
            resolved_drugs,
        )
        traversal = self.graph_traversal.traverse(
            resolved_drugs,
            max_hops=INITIAL_TRAVERSAL_DEPTH,
        )
        paths = traversal["paths"]
        depth_used = traversal["depth_used"]
        logger.info("GraphTraversal -> found %d paths at depth=%d", len(paths), depth_used)

        logger.info("Step 3/6: Mining interaction patterns")
        self.pattern_miner.max_hops = depth_used
        patterns = self.pattern_miner.mine_patterns(paths)
        logger.info("PatternMiner -> extracted %d patterns", len(patterns))

        logger.info("Step 4/6: Triaging pattern severity (depth_used=%d)", depth_used)
        triage_result = self.severity_triage.triage(patterns, depth_used=depth_used)
        significant_patterns = triage_result["significant_patterns"]
        logger.info(
            "SeverityTriage -> %d significant patterns, request_deeper=%s",
            len(significant_patterns),
            triage_result.get("request_deeper_traversal"),
        )

        if triage_result.get("request_deeper_traversal"):
            logger.info(
                "Step 2 retry/6: Deeper graph traversal at depth=%d",
                MAX_TRAVERSAL_DEPTH,
            )
            deeper = self.graph_traversal.traverse(
                resolved_drugs,
                max_hops=MAX_TRAVERSAL_DEPTH,
            )
            paths = self._merge_paths(paths, deeper["paths"])
            depth_used = deeper["depth_used"]
            logger.info(
                "GraphTraversal (deeper) -> total %d paths at depth=%d",
                len(paths),
                depth_used,
            )

            logger.info("Step 3 retry/6: Re-mining patterns after deeper traversal")
            self.pattern_miner.max_hops = depth_used
            patterns = self.pattern_miner.mine_patterns(paths)
            logger.info("PatternMiner (deeper) -> extracted %d patterns", len(patterns))

            logger.info("Step 4 retry/6: Re-triaging patterns")
            triage_result = self.severity_triage.triage(patterns, depth_used=depth_used)
            significant_patterns = triage_result["significant_patterns"]
            logger.info(
                "SeverityTriage (deeper) -> %d significant patterns",
                len(significant_patterns),
            )

        if not significant_patterns:
            logger.info("Pipeline complete: no significant interactions found")
            return self._empty_result(resolved_drugs)

        pair_patterns = self._expand_pattern_instances(significant_patterns)
        logger.info(
            "Expanded %d patterns into %d drug-pair interactions",
            len(significant_patterns),
            len(pair_patterns),
        )

        logger.info(
            "Step 5/6: Generating unified explanation for %d interaction pairs",
            len(pair_patterns),
        )
        combined = self.explanation.explain_combined(
            significant_patterns,
            pair_patterns,
            resolved_drugs,
        )
        logger.info(
            "ExplanationAgent -> unified report (overall_severity=%s)",
            combined.get("overall_severity"),
        )

        logger.info("Step 6/6: Verifying unified explanation faithfulness")
        verification = self.verification.verify_combined(
            combined["explanation"],
            significant_patterns,
            pair_patterns,
            resolved_drugs,
        )
        logger.info(
            "VerificationAgent -> unified explanation verified=%s",
            verification.get("verified"),
        )

        explanation = verification.get("explanation", combined["explanation"])
        overall_severity = verification.get(
            "overall_severity",
            combined.get("overall_severity", "LOW"),
        )
        all_paths = [
            self._serialize_path(pair.get("path", []))
            for pair in pair_patterns
            if pair.get("path")
        ]

        summary: dict = {
            "explanation": explanation,
            "verified": verification.get("verified", False),
            "overall_severity": overall_severity,
            "paths": all_paths,
        }
        if verification.get("issues"):
            summary["verification_issues"] = verification["issues"]

        interactions = self._format_interaction_pairs(pair_patterns)
        logger.info(
            "Pipeline complete: returning summary + %d interaction pairs",
            len(interactions),
        )

        return {
            "resolved_drugs": resolved_drugs,
            "summary": summary,
            "interactions": interactions,
            "needs_clarification": False,
            "clarification_message": None,
        }
