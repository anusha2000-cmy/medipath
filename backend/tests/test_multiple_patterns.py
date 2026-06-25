"""Graph-only tests for discovering multiple interaction patterns."""

from __future__ import annotations

import unittest

from backend.graph.builder import build_sample_graph
from backend.graph.pattern_miner import PatternMiner
from backend.graph.retriever import GraphRetriever


class MultiplePatternDiscoveryTest(unittest.TestCase):
    """Verify the sample graph yields distinct patterns for multi-drug queries."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.graph = build_sample_graph()
        cls.retriever = GraphRetriever(cls.graph)
        cls.miner = PatternMiner(cls.graph)

    def _pattern_types(self, drug_names: list[str]) -> set[str]:
        paths = self.retriever.find_interaction_paths(drug_names, max_hops=4)
        patterns = self.miner.mine_patterns(paths)
        return {pattern["pattern_type"] for pattern in patterns}

    def test_three_statin_antifungal_patterns(self) -> None:
        """Fluconazole + two statins hits three distinct mechanism types."""
        types = self._pattern_types(["Fluconazole", "Simvastatin", "Atorvastatin"])

        self.assertEqual(
            types,
            {
                "additive effect convergence",
                "enzyme inhibition cascade",
                "shared metabolic pathway",
            },
        )

    def test_four_drug_bleeding_and_cyp_patterns(self) -> None:
        """Antifungal + statin + anticoagulant + antiplatelet spans two motifs."""
        types = self._pattern_types(
            ["Fluconazole", "Simvastatin", "Warfarin", "Aspirin"]
        )

        self.assertEqual(
            types,
            {
                "additive effect convergence",
                "enzyme inhibition cascade",
            },
        )

    def test_five_pattern_polypharmacy(self) -> None:
        """Heavy CYP450 polypharmacy surfaces five distinct pattern types."""
        types = self._pattern_types(
            ["Amiodarone", "Fluconazole", "Omeprazole", "Phenytoin"]
        )

        self.assertEqual(len(types), 5)
        self.assertIn("enzyme inhibition cascade", types)
        self.assertIn("enzyme induction cascade", types)
        self.assertIn("opposing enzyme regulation", types)
        self.assertIn("shared enzyme inhibition", types)
        self.assertIn("shared metabolic pathway", types)


if __name__ == "__main__":
    unittest.main()
