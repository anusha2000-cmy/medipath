"""Knowledge graph construction for drug-drug interaction data.

This module builds and persists a **property graph** using NetworkX (DiGraph).
Neo4j may replace NetworkX later; the schema is designed to map cleanly to a
labeled property graph.

Graph Schema
------------

All nodes carry a ``node_type`` attribute (one of the labels below) plus
type-specific fields. Node IDs are stable string keys prefixed by entity kind
(e.g. ``drug:warfarin``, ``enzyme:cyp3a4``).

**Nodes**

+----------------+------------------------------------------+
| node_type      | Attributes                               |
+================+==========================================+
| Drug           | id, name, rxnorm_id                      |
| Enzyme         | id, name  (e.g. CYP3A4, CYP2D6, CYP2C9) |
| Protein        | id, name                                 |
| Effect         | id, name  (e.g. "increased bleeding     |
|                | risk", "QT prolongation")                |
| Condition      | id, name  (e.g. "active bleeding")      |
+----------------+------------------------------------------+

**Edges** (directed; each edge has a ``type`` attribute)

+---------------------------+-----------------------------------------------+
| type                      | Pattern                                       |
+===========================+===============================================+
| INHIBITS                  | Drug -[INHIBITS]-> Enzyme                      |
| INDUCES                   | Drug -[INDUCES]-> Enzyme                       |
| METABOLIZED_BY            | Drug -[METABOLIZED_BY]-> Enzyme                |
| BINDS_TO                  | Drug -[BINDS_TO]-> Protein                     |
| CAUSES                    | Drug -[CAUSES]-> Effect                        |
| CONTRAINDICATED_WITH      | Drug -[CONTRAINDICATED_WITH]-> Condition       |
+---------------------------+-----------------------------------------------+

Shared-enzyme paths (e.g. Drug A inhibits CYP3A4, Drug B is metabolized by
CYP3A4) are the primary mechanism for discovering indirect drug-drug
interactions during graph traversal.
"""

from __future__ import annotations

from pathlib import Path

import networkx as nx

# ---------------------------------------------------------------------------
# Node / edge type constants
# ---------------------------------------------------------------------------

NODE_DRUG = "Drug"
NODE_ENZYME = "Enzyme"
NODE_PROTEIN = "Protein"
NODE_EFFECT = "Effect"
NODE_CONDITION = "Condition"

EDGE_INHIBITS = "INHIBITS"
EDGE_INDUCES = "INDUCES"
EDGE_METABOLIZED_BY = "METABOLIZED_BY"
EDGE_BINDS_TO = "BINDS_TO"
EDGE_CAUSES = "CAUSES"
EDGE_CONTRAINDICATED_WITH = "CONTRAINDICATED_WITH"

# GraphML requires every node to declare the same attribute keys.
_GRAPHML_NODE_DEFAULTS: dict[str, str] = {
    "node_type": "",
    "name": "",
    "rxnorm_id": "",
}


def _add_drug(graph: nx.DiGraph, node_id: str, name: str, rxnorm_id: str) -> None:
    """Add a Drug node to the graph."""
    graph.add_node(
        node_id,
        node_type=NODE_DRUG,
        name=name,
        rxnorm_id=rxnorm_id,
    )


def _add_enzyme(graph: nx.DiGraph, node_id: str, name: str) -> None:
    """Add an Enzyme node to the graph."""
    graph.add_node(
        node_id,
        node_type=NODE_ENZYME,
        name=name,
        rxnorm_id="",
    )


def _add_protein(graph: nx.DiGraph, node_id: str, name: str) -> None:
    """Add a Protein node to the graph."""
    graph.add_node(
        node_id,
        node_type=NODE_PROTEIN,
        name=name,
        rxnorm_id="",
    )


def _add_effect(graph: nx.DiGraph, node_id: str, name: str) -> None:
    """Add an Effect node to the graph."""
    graph.add_node(
        node_id,
        node_type=NODE_EFFECT,
        name=name,
        rxnorm_id="",
    )


def _add_condition(graph: nx.DiGraph, node_id: str, name: str) -> None:
    """Add a Condition node to the graph."""
    graph.add_node(
        node_id,
        node_type=NODE_CONDITION,
        name=name,
        rxnorm_id="",
    )


def _add_edge(graph: nx.DiGraph, source: str, target: str, edge_type: str) -> None:
    """Add a typed directed edge between two nodes."""
    graph.add_edge(source, target, type=edge_type)


def build_sample_graph() -> nx.DiGraph:
    """Build a small hand-crafted graph for local testing.

    Contains 12 real drugs with documented pharmacokinetic and
    pharmacodynamic relationships, centered on CYP450 enzymes (especially
    CYP3A4, CYP2D6, CYP2C9, CYP2C19). Indirect interaction paths emerge when
    one drug inhibits an enzyme that metabolizes another (e.g. Fluconazole
    -> CYP3A4 <- Simvastatin).

    Returns:
        A NetworkX DiGraph conforming to the MediPath schema.
    """
    g = nx.DiGraph()

    # --- Drugs (RxNorm IDs from the NLM RxNorm vocabulary) -------------------
    drugs = [
        ("drug:warfarin", "Warfarin", "11289"),
        ("drug:aspirin", "Aspirin", "1191"),
        ("drug:fluconazole", "Fluconazole", "4450"),
        ("drug:simvastatin", "Simvastatin", "36567"),
        ("drug:omeprazole", "Omeprazole", "7646"),
        ("drug:clopidogrel", "Clopidogrel", "32968"),
        ("drug:amiodarone", "Amiodarone", "703"),
        ("drug:metoprolol", "Metoprolol", "6918"),
        ("drug:codeine", "Codeine", "2670"),
        ("drug:ketoconazole", "Ketoconazole", "6135"),
        ("drug:atorvastatin", "Atorvastatin", "83367"),
        ("drug:phenytoin", "Phenytoin", "8183"),
        ("drug:sertraline", "Sertraline", "36437"),
        ("drug:ibuprofen", "Ibuprofen", "5640"),
    ]
    for node_id, name, rxnorm_id in drugs:
        _add_drug(g, node_id, name, rxnorm_id)

    # --- Enzymes -------------------------------------------------------------
    enzymes = [
        ("enzyme:cyp3a4", "CYP3A4"),
        ("enzyme:cyp2d6", "CYP2D6"),
        ("enzyme:cyp2c9", "CYP2C9"),
        ("enzyme:cyp2c19", "CYP2C19"),
        ("enzyme:cyp2b6", "CYP2B6"),
    ]
    for node_id, name in enzymes:
        _add_enzyme(g, node_id, name)

    # --- Proteins ------------------------------------------------------------
    proteins = [
        ("protein:cox1", "COX-1"),
        ("protein:vkor", "Vitamin K epoxide reductase"),
    ]
    for node_id, name in proteins:
        _add_protein(g, node_id, name)

    # --- Effects -------------------------------------------------------------
    effects = [
        ("effect:bleeding", "increased bleeding risk"),
        ("effect:qt_prolongation", "QT prolongation"),
        ("effect:myopathy", "myopathy and rhabdomyolysis risk"),
        ("effect:reduced_antiplatelet", "reduced antiplatelet effect"),
        ("effect:reduced_analgesia", "reduced analgesic effect"),
        ("effect:elevated_levels", "elevated drug plasma levels"),
    ]
    for node_id, name in effects:
        _add_effect(g, node_id, name)

    # --- Conditions ----------------------------------------------------------
    conditions = [
        ("condition:active_bleeding", "active bleeding"),
        ("condition:peptic_ulcer", "peptic ulcer disease"),
    ]
    for node_id, name in conditions:
        _add_condition(g, node_id, name)

    # --- Drug -> Enzyme: INHIBITS -------------------------------------------
    # Fluconazole: moderate inhibitor of CYP2C9, CYP3A4, CYP2C19
    _add_edge(g, "drug:fluconazole", "enzyme:cyp2c9", EDGE_INHIBITS)
    _add_edge(g, "drug:fluconazole", "enzyme:cyp3a4", EDGE_INHIBITS)
    _add_edge(g, "drug:fluconazole", "enzyme:cyp2c19", EDGE_INHIBITS)
    # Ketoconazole: strong CYP3A4 inhibitor
    _add_edge(g, "drug:ketoconazole", "enzyme:cyp3a4", EDGE_INHIBITS)
    # Omeprazole: moderate CYP2C19 inhibitor (clinically significant for clopidogrel)
    _add_edge(g, "drug:omeprazole", "enzyme:cyp2c19", EDGE_INHIBITS)
    # Amiodarone: inhibitor of CYP2C9, CYP3A4, CYP2D6
    _add_edge(g, "drug:amiodarone", "enzyme:cyp2c9", EDGE_INHIBITS)
    _add_edge(g, "drug:amiodarone", "enzyme:cyp3a4", EDGE_INHIBITS)
    _add_edge(g, "drug:amiodarone", "enzyme:cyp2d6", EDGE_INHIBITS)
    # Sertraline: weak-moderate CYP2D6 inhibitor
    _add_edge(g, "drug:sertraline", "enzyme:cyp2d6", EDGE_INHIBITS)

    # --- Drug -> Enzyme: INDUCES --------------------------------------------
    # Phenytoin: potent CYP inducer (3A4, 2C9)
    _add_edge(g, "drug:phenytoin", "enzyme:cyp3a4", EDGE_INDUCES)
    _add_edge(g, "drug:phenytoin", "enzyme:cyp2c9", EDGE_INDUCES)

    # --- Drug -> Enzyme: METABOLIZED_BY -------------------------------------
    _add_edge(g, "drug:warfarin", "enzyme:cyp2c9", EDGE_METABOLIZED_BY)
    _add_edge(g, "drug:simvastatin", "enzyme:cyp3a4", EDGE_METABOLIZED_BY)
    _add_edge(g, "drug:atorvastatin", "enzyme:cyp3a4", EDGE_METABOLIZED_BY)
    _add_edge(g, "drug:clopidogrel", "enzyme:cyp2c19", EDGE_METABOLIZED_BY)
    _add_edge(g, "drug:clopidogrel", "enzyme:cyp3a4", EDGE_METABOLIZED_BY)
    _add_edge(g, "drug:clopidogrel", "enzyme:cyp2b6", EDGE_METABOLIZED_BY)
    _add_edge(g, "drug:omeprazole", "enzyme:cyp2c19", EDGE_METABOLIZED_BY)
    _add_edge(g, "drug:omeprazole", "enzyme:cyp3a4", EDGE_METABOLIZED_BY)
    _add_edge(g, "drug:metoprolol", "enzyme:cyp2d6", EDGE_METABOLIZED_BY)
    _add_edge(g, "drug:codeine", "enzyme:cyp2d6", EDGE_METABOLIZED_BY)
    _add_edge(g, "drug:phenytoin", "enzyme:cyp2c9", EDGE_METABOLIZED_BY)
    _add_edge(g, "drug:phenytoin", "enzyme:cyp2c19", EDGE_METABOLIZED_BY)

    # --- Drug -> Protein: BINDS_TO ------------------------------------------
    _add_edge(g, "drug:aspirin", "protein:cox1", EDGE_BINDS_TO)
    _add_edge(g, "drug:warfarin", "protein:vkor", EDGE_BINDS_TO)

    # --- Drug -> Effect: CAUSES ---------------------------------------------
    _add_edge(g, "drug:warfarin", "effect:bleeding", EDGE_CAUSES)
    _add_edge(g, "drug:aspirin", "effect:bleeding", EDGE_CAUSES)
    _add_edge(g, "drug:ibuprofen", "effect:bleeding", EDGE_CAUSES)
    _add_edge(g, "drug:amiodarone", "effect:qt_prolongation", EDGE_CAUSES)
    _add_edge(g, "drug:simvastatin", "effect:myopathy", EDGE_CAUSES)
    _add_edge(g, "drug:atorvastatin", "effect:myopathy", EDGE_CAUSES)
    # Omeprazole CYP2C19 inhibition reduces clopidogrel activation
    _add_edge(g, "drug:omeprazole", "effect:reduced_antiplatelet", EDGE_CAUSES)
    _add_edge(g, "drug:sertraline", "effect:reduced_analgesia", EDGE_CAUSES)
    _add_edge(g, "drug:fluconazole", "effect:elevated_levels", EDGE_CAUSES)
    _add_edge(g, "drug:ketoconazole", "effect:elevated_levels", EDGE_CAUSES)

    # --- Drug -> Condition: CONTRAINDICATED_WITH --------------------------
    _add_edge(g, "drug:warfarin", "condition:active_bleeding", EDGE_CONTRAINDICATED_WITH)
    _add_edge(g, "drug:warfarin", "condition:peptic_ulcer", EDGE_CONTRAINDICATED_WITH)
    _add_edge(g, "drug:aspirin", "condition:active_bleeding", EDGE_CONTRAINDICATED_WITH)
    _add_edge(g, "drug:aspirin", "condition:peptic_ulcer", EDGE_CONTRAINDICATED_WITH)
    _add_edge(g, "drug:ketoconazole", "condition:peptic_ulcer", EDGE_CONTRAINDICATED_WITH)

    return g


def save_graph(graph: nx.DiGraph, path: str | Path) -> None:
    """Persist a graph to disk in GraphML format.

    GraphML is an XML-based format supported natively by NetworkX and importable
    into tools like Gephi and yEd. All node attributes (``node_type``, ``name``,
    ``rxnorm_id``) and edge attributes (``type``) are preserved.

    Args:
        graph: NetworkX DiGraph conforming to the MediPath schema.
        path: Output file path (convention: ``*.graphml``).
    """
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)

    # Ensure every node has the full attribute set required by GraphML.
    for node_id in graph.nodes:
        for key, default in _GRAPHML_NODE_DEFAULTS.items():
            if key not in graph.nodes[node_id]:
                graph.nodes[node_id][key] = default

    nx.write_graphml(graph, output)


def load_graph(path: str | Path) -> nx.DiGraph:
    """Load a graph from a GraphML file.

    Args:
        path: Path to a GraphML file previously written by :func:`save_graph`.

    Returns:
        NetworkX DiGraph with node and edge attributes restored.
    """
    return nx.read_graphml(Path(path))


def load_raw_interaction_data(source_path: str) -> list[dict]:
    """Load raw drug interaction records from a data source file.

    Args:
        source_path: Path to the raw interaction dataset.

    Returns:
        List of raw interaction record dictionaries.
    """
    pass


def normalize_drug_entities(records: list[dict]) -> list[dict]:
    """Normalize drug names and identifiers across heterogeneous sources.

    Args:
        records: Raw interaction records with potentially inconsistent naming.

    Returns:
        Records with standardized drug identifiers (e.g., RxNorm, DrugBank IDs).
    """
    pass


def build_interaction_graph(records: list[dict]) -> nx.DiGraph:
    """Construct a property graph from normalized interaction records.

    Creates nodes for drugs, enzymes, and pathways, and edges for
    pharmacokinetic and pharmacodynamic interactions.

    Args:
        records: Normalized interaction records.

    Returns:
        NetworkX DiGraph conforming to the MediPath schema.
    """
    pass


def persist_graph(graph: nx.DiGraph, output_path: str) -> None:
    """Serialize the knowledge graph to disk (GraphML).

    Args:
        graph: Constructed interaction graph.
        output_path: Destination file path.
    """
    save_graph(graph, output_path)
