"""Pattern mining over the drug interaction knowledge graph.

Discovers recurring interaction motifs (e.g., CYP450 inhibition chains,
additive QT prolongation) to enrich retrieval and agent reasoning.
"""

from __future__ import annotations

import networkx as nx

from backend.graph.builder import NODE_EFFECT
from backend.graph.retriever import PathStep

# Effect nodes considered clinically severe for rule-based scoring.
# IDs match the sample graph; extend as the knowledge graph grows.
_SEVERE_EFFECT_IDS: frozenset[str] = frozenset(
    {
        "effect:bleeding",
        "effect:qt_prolongation",
        "effect:myopathy",
    }
)

# Canonical edge-type sequences for bidirectional enzyme-mediated patterns.
# Both traversal orders (A→B and B→A) map to the same structural key.
_CANONICAL_ENZYME_PATTERNS: dict[frozenset[str], tuple[str, ...]] = {
    frozenset({"INHIBITS", "METABOLIZED_BY"}): ("INHIBITS", "METABOLIZED_BY"),
    frozenset({"INDUCES", "METABOLIZED_BY"}): ("INDUCES", "METABOLIZED_BY"),
    frozenset({"INHIBITS", "INDUCES"}): ("INHIBITS", "INDUCES"),
    frozenset({"METABOLIZED_BY", "INHIBITS"}): ("INHIBITS", "METABOLIZED_BY"),
    frozenset({"METABOLIZED_BY", "INDUCES"}): ("INDUCES", "METABOLIZED_BY"),
}

# Human-readable labels for known edge-type motifs.
_PATTERN_TYPE_LABELS: dict[tuple[str, ...], str] = {
    ("INHIBITS", "METABOLIZED_BY"): "enzyme inhibition cascade",
    ("INDUCES", "METABOLIZED_BY"): "enzyme induction cascade",
    ("INHIBITS", "INDUCES"): "opposing enzyme regulation",
    ("CAUSES", "CAUSES"): "additive effect convergence",
    ("INHIBITS", "INHIBITS"): "shared enzyme inhibition",
    ("METABOLIZED_BY", "METABOLIZED_BY"): "shared metabolic pathway",
    ("BINDS_TO", "BINDS_TO"): "shared protein target",
}

# Reference max path length used by GraphRetriever; drives the length score.
_DEFAULT_MAX_HOPS = 4


class PatternMiner:
    """Group and rank interaction paths by structural motif and severity."""

    def __init__(self, graph: nx.DiGraph, max_hops: int = _DEFAULT_MAX_HOPS) -> None:
        """Initialize the miner with the knowledge graph.

        Args:
            graph: NetworkX DiGraph built by :mod:`backend.graph.builder`.
            max_hops: Maximum path length used for normalizing length scores.
        """
        self.graph = graph
        self.max_hops = max_hops

    def _node_type(self, node_id: str) -> str:
        return self.graph.nodes[node_id].get("node_type", "")

    def _structural_pattern(self, path: list[PathStep]) -> tuple[str, ...]:
        """Return the canonical edge-type sequence for a path.

        Paths that differ only in traversal direction or specific node IDs
        but share the same edge-type skeleton receive the same key.
        """
        edges = tuple(step[1] for step in path)

        if len(edges) == 2:
            canonical = _CANONICAL_ENZYME_PATTERNS.get(frozenset(edges))
            if canonical is not None:
                return canonical

        return edges

    def _pattern_type_label(self, edge_pattern: tuple[str, ...]) -> str:
        """Map an edge-type sequence to a human-readable pattern name."""
        label = _PATTERN_TYPE_LABELS.get(edge_pattern)
        if label is not None:
            return label

        if len(edge_pattern) == 1:
            return f"direct {edge_pattern[0].lower().replace('_', ' ')} link"

        joined = " → ".join(edge_pattern)
        return f"multi-hop path ({joined})"

    def _path_ends_in_severe_effect(self, path: list[PathStep]) -> bool:
        """True when the path terminates on a known severe Effect node."""
        if not path:
            return False

        terminal = path[-1][2]
        return (
            self._node_type(terminal) == NODE_EFFECT
            and terminal in _SEVERE_EFFECT_IDS
        )

    def _path_contains_severe_effect(self, path: list[PathStep]) -> bool:
        """True when any step touches a known severe Effect node."""
        for source, _, target in path:
            for node_id in (source, target):
                if (
                    self._node_type(node_id) == NODE_EFFECT
                    and node_id in _SEVERE_EFFECT_IDS
                ):
                    return True
        return False

    def _score_path(self, path: list[PathStep]) -> float:
        """Compute a rule-based severity score in [0, 1] for one path.

        Scoring combines two components:

        1. **Path length (60%)** — shorter paths imply a more direct
           mechanistic link and score higher.  Normalized against
           ``max_hops``: a 1-edge path scores 1.0, a path at the hop
           limit scores 0.25.

        2. **Severe effect endpoint (40%)** — paths whose last step lands
           on a known severe Effect node (e.g. bleeding, QT prolongation)
           receive the full effect bonus.  Paths that merely pass through
           a severe effect receive a partial bonus.
        """
        if not path:
            return 0.0

        hop_count = len(path)

        # Shorter = more direct = higher score.
        length_score = (self.max_hops - hop_count + 1) / self.max_hops
        length_score = max(0.0, min(1.0, length_score))

        # Effect bonus: full weight when the path ends on a severe effect,
        # partial when a severe effect appears elsewhere on the path.
        if self._path_ends_in_severe_effect(path):
            effect_score = 1.0
        elif self._path_contains_severe_effect(path):
            effect_score = 0.5
        else:
            effect_score = 0.0

        severity = 0.6 * length_score + 0.4 * effect_score
        return round(min(1.0, max(0.0, severity)), 4)

    def mine_patterns(
        self,
        paths: list[list[PathStep]],
        top_k: int = 5,
    ) -> list[dict]:
        """Group paths by structural motif and return the top-k by severity.

        Args:
            paths: Interaction paths from :meth:`GraphRetriever.find_interaction_paths`.
            top_k: Maximum number of distinct patterns to return.

        Returns:
            List of dicts, each containing:

            - ``pattern_type`` — human-readable motif label
            - ``path`` — highest-scoring concrete path instance for the motif
            - ``instances`` — all path instances sharing this motif
            - ``severity_score`` — rule-based score in [0, 1]
            - ``edge_pattern`` — canonical edge-type sequence for the group
            - ``support`` — number of path instances sharing this motif
        """
        if not paths or top_k <= 0:
            return []

        groups: dict[tuple[str, ...], list[tuple[list[PathStep], float]]] = {}

        for path in paths:
            if not path:
                continue

            pattern_key = self._structural_pattern(path)
            score = self._score_path(path)
            groups.setdefault(pattern_key, []).append((path, score))

        ranked_patterns: list[dict] = []

        for edge_pattern, instances in groups.items():
            # Representative instance: highest individual path score;
            # ties broken by shorter path length.
            best_path, best_score = max(
                instances,
                key=lambda item: (item[1], -len(item[0])),
            )

            ranked_patterns.append(
                {
                    "pattern_type": self._pattern_type_label(edge_pattern),
                    "path": best_path,
                    "instances": [path for path, _ in instances],
                    "severity_score": best_score,
                    "edge_pattern": edge_pattern,
                    "support": len(instances),
                }
            )

        ranked_patterns.sort(
            key=lambda entry: (entry["severity_score"], entry["support"]),
            reverse=True,
        )

        return ranked_patterns[:top_k]


def extract_interaction_motifs(graph: object, min_support: float = 0.01) -> list[dict]:
    """Mine frequent subgraph patterns from the interaction graph.

    Args:
        graph: The knowledge graph instance.
        min_support: Minimum frequency threshold for motif inclusion.

    Returns:
        List of discovered motifs with node/edge patterns and support counts.
    """
    pass


def classify_interaction_type(
    source_drug: str,
    target_drug: str,
    graph: object,
) -> str:
    """Classify the interaction type between two drugs using graph patterns.

    Args:
        source_drug: Identifier of the first drug.
        target_drug: Identifier of the second drug.
        graph: The knowledge graph instance.

    Returns:
        Interaction classification (e.g., 'CYP_inhibition', 'additive_effect').
    """
    pass


def enrich_subgraph_with_patterns(
    subgraph: dict,
    motifs: list[dict],
) -> dict:
    """Augment a retrieved subgraph with matched interaction motifs.

    Args:
        subgraph: Subgraph from the retriever.
        motifs: Discovered interaction motifs.

    Returns:
        Enriched subgraph with pattern annotations.
    """
    pass
