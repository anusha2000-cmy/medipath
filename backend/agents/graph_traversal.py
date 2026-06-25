"""Graph Traversal agent — explores the knowledge graph for interaction paths.

Orchestrates multi-hop graph walks from resolved drug entities to discover
direct and indirect interaction pathways between medications.
"""

from __future__ import annotations

import networkx as nx

from backend.graph.retriever import GraphRetriever, PathStep

INITIAL_TRAVERSAL_DEPTH = 4
MAX_TRAVERSAL_DEPTH = 6


class GraphTraversalAgent:
    """Find interaction paths between drugs via multi-hop graph traversal."""

    def __init__(self, graph: nx.DiGraph) -> None:
        """Initialize the agent with a knowledge graph.

        Args:
            graph: NetworkX DiGraph built by :mod:`backend.graph.builder`.
        """
        self.graph = graph
        self._retriever = GraphRetriever(graph)

    def traverse(
        self,
        drug_names: list[str],
        max_hops: int = INITIAL_TRAVERSAL_DEPTH,
    ) -> dict:
        """Find interaction paths connecting the given drugs.

        Args:
            drug_names: Canonical drug names resolved from user input.
            max_hops: Maximum number of edges allowed in each path.

        Returns:
            Dict with ``paths`` (list of path step lists) and ``depth_used``
            (the hop limit applied for this traversal pass).
        """
        paths = self._retriever.find_interaction_paths(drug_names, max_hops=max_hops)
        return {
            "paths": paths,
            "depth_used": max_hops,
        }


def find_direct_interactions(
    drug_ids: list[str],
    graph: object,
) -> list[dict]:
    """Find all direct drug-drug interaction edges among the given drugs.

    Args:
        drug_ids: Canonical identifiers of drugs in the query set.
        graph: The knowledge graph for entity lookup.

    Returns:
        List of direct interaction records with mechanism and severity hints.
    """
    pass


def find_indirect_paths(
    source_drug: str,
    target_drug: str,
    graph: object,
    max_hops: int = 3,
) -> list[dict]:
    """Find indirect interaction paths between two drugs via intermediate nodes.

    Args:
        source_drug: Canonical ID of the source drug.
        target_drug: Canonical ID of the target drug.
        graph: The knowledge graph for entity lookup.
        max_hops: Maximum path length to explore.

    Returns:
        List of paths with intermediate nodes (enzymes, pathways, co-medications).
    """
    pass


def aggregate_traversal_results(
    direct: list[dict],
    indirect: list[dict],
) -> dict:
    """Combine direct and indirect traversal results into a unified view.

    Args:
        direct: Direct interaction edges.
        indirect: Indirect interaction paths.

    Returns:
        Aggregated traversal report for downstream agents.
    """
    pass
