"""Run all AI–team enrichment work packages in dependency order."""

from __future__ import annotations

import traceback
from typing import Any

from scripts.ai_team_enriched.common import ensure_dirs, update_manifest


def main() -> int:
    """Execute W1–W13 sequentially; record failures without aborting the rest."""
    ensure_dirs()
    packages = [
        ("W1", "scripts.ai_team_enriched.w1_error_typology"),
        ("W2", "scripts.ai_team_enriched.w2_clinical_utility"),
        ("W3", "scripts.ai_team_enriched.w3_operating_parity"),
        ("W4", "scripts.ai_team_enriched.w4_consensus_strata"),
        ("W5", "scripts.ai_team_enriched.w5_calibration"),
        ("W6", "scripts.ai_team_enriched.w6_team_size_ablation"),
        ("W7", "scripts.ai_team_enriched.w7_both_wrong"),
        ("W8", "scripts.ai_team_enriched.w8_production_gain"),
        ("W9", "scripts.ai_team_enriched.w9_dca"),
        ("W10", "scripts.ai_team_enriched.w10_nri_idi"),
        ("W11", "scripts.ai_team_enriched.w11_learning_ai"),
        ("W12", "scripts.ai_team_enriched.w12_feedback_sensitivity"),
        ("W13", "scripts.ai_team_enriched.w13_merge_narrative_figures"),
    ]
    results: dict[str, Any] = {}
    failures: list[str] = []
    for name, module_path in packages:
        print(f"==> {name} ({module_path})")
        try:
            module = __import__(module_path, fromlist=["run"])
            results[name] = module.run()
            print(f"    OK: {name}")
        except Exception as exc:  # noqa: BLE001 - pipeline must continue
            failures.append(name)
            tb = traceback.format_exc()
            print(f"    FAIL: {name}: {exc}")
            update_manifest(name, "error", {"error": str(exc), "traceback": tb[-2000:]})
            results[name] = {"status": "error", "error": str(exc)}
    update_manifest(
        "run_all",
        "ok" if not failures else "partial",
        {"failures": failures, "completed": [k for k in results if k not in failures]},
    )
    print("Done. Failures:", failures or "none")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
