"""Graph RAG retriever for drug interaction subgraphs.

Retrieves relevant subgraphs and context from the knowledge graph given
a set of query drugs, supporting multi-hop traversal for interaction discovery.
"""

from __future__ import annotations

from itertools import combinations

import networkx as nx

from backend.graph.builder import NODE_DRUG, NODE_EFFECT, NODE_ENZYME, NODE_PROTEIN

# Intermediate node types allowed on paths between two drugs.
_INTERMEDIATE_TYPES = {NODE_ENZYME, NODE_PROTEIN, NODE_EFFECT}

PathStep = tuple[str, str, str]


class GraphRetriever:
    """Find interaction paths between query drugs via shared graph entities.

    Traversal treats edges as **bidirectional** for discovery purposes (e.g.
    ``Drug A -[CAUSES]-> Effect <-[CAUSES]- Drug B``), while each returned
    step records the canonical edge ``type`` from the underlying directed graph.
    """

    def __init__(self, graph: nx.DiGraph) -> None:
        """Initialize the retriever with a MediPath knowledge graph.

        Args:
            graph: NetworkX DiGraph built by :mod:`backend.graph.builder`.
        """
        self.graph = graph
        self._drug_name_index = self._build_drug_name_index()

    def _build_drug_name_index(self) -> dict[str, str]:
        """Map lowercase drug names to graph node IDs."""
        index: dict[str, str] = {}
        for node_id, data in self.graph.nodes(data=True):
            if data.get("node_type") == NODE_DRUG:
                index[data["name"].lower()] = node_id
        return index

    def resolve_drug_names(self, drug_names: list[str]) -> list[str]:
        """Resolve human-readable drug names to graph node IDs.

        Matching is case-insensitive on the ``name`` attribute of Drug nodes.

        Args:
            drug_names: User-provided drug names.

        Returns:
            List of resolved node IDs in the same order as the input.

        Raises:
            ValueError: If any name cannot be matched to a Drug node.
        """
        resolved: list[str] = []
        missing: list[str] = []

        for name in drug_names:
            node_id = self._drug_name_index.get(name.lower())
            if node_id is None:
                missing.append(name)
            else:
                resolved.append(node_id)

        if missing:
            known = sorted(data["name"] for _, data in self.graph.nodes(data=True) if data.get("node_type") == NODE_DRUG)
            raise ValueError(
                f"Unknown drug(s): {missing}. Known drugs: {known}"
            )

        return resolved

    def _node_type(self, node_id: str) -> str:
        return self.graph.nodes[node_id].get("node_type", "")

    def _display_name(self, node_id: str) -> str:
        return self.graph.nodes[node_id].get("name", node_id)

    def _is_valid_intermediate(self, node_id: str) -> bool:
        return self._node_type(node_id) in _INTERMEDIATE_TYPES

    def _adjacent_steps(self, node_id: str) -> list[tuple[str, PathStep]]:
        """Return ``(neighbor, step)`` for every node reachable in one hop.

        Each *step* is a ``(source, edge_type, target)`` triple in the
        graph's stored edge direction, whether traversing forward or backward.
        """
        adjacent: list[tuple[str, PathStep]] = []

        for successor in self.graph.successors(node_id):
            edge_type = self.graph.edges[node_id, successor]["type"]
            adjacent.append((successor, (node_id, edge_type, successor)))

        for predecessor in self.graph.predecessors(node_id):
            edge_type = self.graph.edges[predecessor, node_id]["type"]
            adjacent.append((predecessor, (predecessor, edge_type, node_id)))

        return adjacent

    def _find_paths_between(
        self,
        source: str,
        target: str,
        max_hops: int,
    ) -> list[list[PathStep]]:
        """Find all simple paths from *source* to *target* within *max_hops* edges."""
        if source == target:
            return []

        found: list[list[PathStep]] = []

        def dfs(
            current: str,
            hops_remaining: int,
            visited: set[str],
            path: list[PathStep],
        ) -> None:
            if current == target:
                if path:
                    found.append(path.copy())
                return

            if hops_remaining == 0:
                return

            for neighbor, step in self._adjacent_steps(current):
                if neighbor in visited:
                    continue

                if neighbor != target and not self._is_valid_intermediate(neighbor):
                    continue

                visited.add(neighbor)
                path.append(step)
                dfs(neighbor, hops_remaining - 1, visited, path)
                path.pop()
                visited.remove(neighbor)

        dfs(source, max_hops, {source}, [])
        return found

    def _mechanism_key(
        self,
        drug_a: str,
        drug_b: str,
        path: list[PathStep],
    ) -> tuple:
        """Key for deduplicating paths that share the same interaction mechanism."""
        pair = tuple(sorted((drug_a, drug_b)))

        intermediates = sorted(
            {
                step[2]
                for step in path[:-1]
                if self._is_valid_intermediate(step[2])
            }
            | {
                step[0]
                for step in path[1:]
                if self._is_valid_intermediate(step[0])
            }
        )

        edge_types = tuple(step[1] for step in path)
        return (pair, tuple(intermediates), edge_types)

    def find_interaction_paths(
        self,
        drug_names: list[str],
        max_hops: int = 4,
    ) -> list[list[PathStep]]:
        """Find reasoning paths connecting every pair of input drugs.

        Performs multi-hop traversal (default depth 4) through shared enzymes,
        proteins, or effects. Each path is a list of ``(node, edge_type, node)``
        triples forming the full chain from one drug to another.

        Args:
            drug_names: Human-readable drug names to check for interactions.
            max_hops: Maximum number of edges allowed in a path.

        Returns:
            Deduplicated list of paths; each path is a list of step triples.
        """
        if len(drug_names) < 2:
            return []

        drug_ids = self.resolve_drug_names(drug_names)
        seen_mechanisms: set[tuple] = set()
        unique_paths: list[list[PathStep]] = []

        for source, target in combinations(drug_ids, 2):
            for path in self._find_paths_between(source, target, max_hops):
                key = self._mechanism_key(source, target, path)
                if key in seen_mechanisms:
                    continue
                seen_mechanisms.add(key)
                unique_paths.append(path)

        return unique_paths

    def format_path(self, path: list[PathStep]) -> str:
        """Render a path as a human-readable chain for debugging or RAG context."""
        if not path:
            return ""

        if len(path) == 2:
            (s0, e0, t0), (s1, e1, t1) = path
            shared = next(
                (
                    n
                    for n in (t0, t1, s0, s1)
                    if self._is_valid_intermediate(n)
                ),
                None,
            )
            if shared is not None:
                return (
                    f"{self._display_name(s0)} -[{e0}]-> {self._display_name(shared)} "
                    f"<-[{e1}]- {self._display_name(s1)}"
                )

        parts = [self._display_name(path[0][0])]
        for _, edge_type, target in path:
            parts.append(f"-[{edge_type}]-> {self._display_name(target)}")
        return " ".join(parts)


def retrieve_subgraph(
    graph: nx.DiGraph,
    drug_ids: list[str],
    max_hops: int = 2,
) -> dict:
    """Retrieve a localized subgraph around the given drugs.

    Args:
        graph: The knowledge graph instance.
        drug_ids: List of drug identifiers to anchor the retrieval.
        max_hops: Maximum traversal depth from anchor nodes.

    Returns:
        Subgraph containing nodes, edges, and metadata for RAG context.
    """
    retriever = GraphRetriever(graph)
    paths = []
    for source, target in combinations(drug_ids, 2):
        paths.extend(retriever._find_paths_between(source, target, max_hops))

    nodes: set[str] = set()
    edges: list[PathStep] = []
    for path in paths:
        for step in path:
            nodes.add(step[0])
            nodes.add(step[2])
            edges.append(step)

    return {
        "nodes": list(nodes),
        "edges": edges,
        "paths": paths,
    }


def rank_interaction_paths(
    subgraph: dict,
    query_drugs: list[str],
) -> list[dict]:
    """Rank interaction paths by relevance and evidence strength.

    Args:
        subgraph: Retrieved subgraph from the knowledge graph.
        query_drugs: Drugs in the user's current medication list.

    Returns:
        Ordered list of interaction paths with scores and supporting evidence.
    """
    pass


def format_graph_context(ranked_paths: list[dict]) -> str:
    """Format retrieved graph paths into a text context for LLM agents.

    Args:
        ranked_paths: Ranked interaction paths from graph retrieval.

    Returns:
        Structured text context suitable for agent prompts.
    """
    pass


if __name__ == "__main__":
    from backend.graph.builder import build_sample_graph

    graph = build_sample_graph()
    retriever = GraphRetriever(graph)

    print("Interaction paths: Warfarin + Aspirin")
    print("=" * 60)

    paths = retriever.find_interaction_paths(["Warfarin", "Aspirin"], max_hops=4)

    if not paths:
        print("No paths found.")
    else:
        for i, path in enumerate(paths, start=1):
            print(f"\nPath {i}:")
            print(f"  {retriever.format_path(path)}")
            for step in path:
                src, edge_type, dst = step
                print(
                    f"    ({retriever._display_name(src)}, {edge_type}, "
                    f"{retriever._display_name(dst)})"
                )
