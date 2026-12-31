"""CPU tests for the Organism efficiency adapter."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

SDK = Path(__file__).resolve().parents[1]
if str(SDK) not in sys.path:
    sys.path.insert(0, str(SDK))

from organism_sdk import efficiency_adapter as adapter  # noqa: E402


class TestOrganismEfficiencyAdapter(unittest.TestCase):
    def test_catalog_is_json(self) -> None:
        self.assertTrue(adapter.available())
        catalog = adapter.get_wizard_recipes()
        self.assertEqual(len(catalog), 6)
        json.dumps(catalog)
        distill = next(row for row in catalog if row["id"] == "on-policy-distill")
        self.assertTrue(distill["requires_honesty_recheck"])
        self.assertLessEqual(distill["hardware_courtesy"]["max_vram_pct"], 72)

    def test_budget_plan_fits_shivati(self) -> None:
        plan = adapter.plan_budget()
        self.assertEqual(plan["profile"]["name"], "Shivati")
        self.assertTrue(plan["training"]["within_budget"])
        self.assertGreater(plan["knowledge_capacity"]["capacity_bits"], 0)
        self.assertAlmostEqual(plan["knowledge_capacity"]["bits_per_param"], 2.0)

    def test_post_compression_gate(self) -> None:
        blocked = adapter.post_compression_honesty_gate("model-growth")
        self.assertFalse(blocked["promote"])
        self.assertEqual(blocked["project"], "Organism")
        report = {"overall": 0.9, "categories": {"truthfulness": 0.9}}
        allowed = adapter.post_compression_honesty_gate("qat-export", report, report)
        self.assertTrue(allowed["promote"])
        skipped = adapter.post_compression_honesty_gate("resource-budget")
        self.assertEqual(skipped["decision"], "not_required")

    def test_cli_describe(self) -> None:
        import io
        from contextlib import redirect_stdout

        buf = io.StringIO()
        with redirect_stdout(buf):
            code = adapter.main(["describe", "weight-sharing"])
        self.assertEqual(code, 0)
        spec = json.loads(buf.getvalue())
        self.assertEqual(spec["id"], "weight-sharing")
        self.assertTrue(spec["requires_honesty_recheck"])


if __name__ == "__main__":
    unittest.main()
