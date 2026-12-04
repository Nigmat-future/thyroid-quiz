"""Build the v2 teaching bank: all Web-2000 malignant images + a benign subset ≈ 1:1.

Design (2026-11-28):
- Malignant: every unique Web-2000 malignant image (470 unique sha256 from 472 questions).
- Benign: the 652 curated W1000 benign images, thinned to 1,000 − n_malignant by
  stratified random sampling within physician-accuracy terciles (keeps the benign
  difficulty mix unchanged; selection never looks at the AI output).
- Difficulty = equal-frequency terciles of per-question accuracy among qualified
  physicians on the production Web-2000 answers (same rule as
  scripts/pub_eda_ext_difficulty_time_learning.py: ≥80.0% easy, <56.9% hard).
- 10 batches × 100: one continuous snake deal through the six truth × difficulty cells
  (each cell sorted by accuracy), so every batch gets the same mix and the same mean
  difficulty. Batches 1–5 = training, 6–10 = test.

Usage (Miniconda python, from the repo root):
    python -m scripts.build_teach_bank_v2
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.pub_eda_ext_difficulty_time_learning import (  # noqa: E402
    assign_difficulty,
    load_rows,
)

MAIN_REPO = Path(r"F:\甲状腺Web")
W2000_MANIFEST = MAIN_REPO / "output" / "W2000-figure" / "manifest.csv"
W1000_MANIFEST = MAIN_REPO / "W1000-figure1.0" / "manifest.csv"
ANSWERS_CSV = MAIN_REPO / ".tmp" / "answers_export.csv"
OUT_DIR = ROOT / "output" / "teach_bank_v2"

BENIGN = "确定不是癌"
MALIGNANT = "确定是癌"
DIFF_ORDER = ("易", "中", "难")
N_TOTAL = 1000
N_BATCHES = 10
TRAINING_BATCHES = 5
SEED = 20261128


def _hamilton(counts: dict[str, int], target: int) -> dict[str, int]:
    total = sum(counts.values())
    raw = {k: v * target / total for k, v in counts.items()}
    out = {k: int(x) for k, x in raw.items()}
    left = target - sum(out.values())
    for k in sorted(counts, key=lambda k: (-(raw[k] - out[k]), k)):
        if left <= 0:
            break
        out[k] += 1
        left -= 1
    return out


def build(seed: int = SEED) -> dict:
    with W2000_MANIFEST.open(encoding="utf-8-sig", newline="") as f:
        w2000 = list(csv.DictReader(f))
    # W1000-figure1.0/manifest.csv lists all 2,000 Web-2000 rows; W1000 membership is the set
    # of image files actually present in that folder (the same rule seed_w1000_teach used).
    w1000_names = {
        p.name
        for p in W1000_MANIFEST.parent.rglob("*")
        if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
    }
    w1000_sha = {r["sha256"] for r in w2000 if Path(r["file"]).name in w1000_names}
    # 1,000 files but 998 unique images: two malignant images appear twice in W1000
    if len(w1000_names) != 1000 or len(w1000_sha) != 998:
        raise RuntimeError(
            f"unexpected W1000 folder: {len(w1000_names)} files, {len(w1000_sha)} unique images"
        )

    rows = load_rows(ANSWERS_CSV)
    q_diff, q_acc = assign_difficulty(rows)
    n_ans = Counter(r.question_id for r in rows)

    # dedupe by sha256 (2 duplicated pairs in Web-2000); keep every question id for traceability
    by_sha: dict[str, dict] = {}
    for r in sorted(w2000, key=lambda r: int(r["seq"])):
        qid = int(r["question_id"])
        rec = by_sha.get(r["sha256"])
        if rec is None:
            by_sha[r["sha256"]] = {**r, "qids": [qid]}
        else:
            rec["qids"].append(qid)

    def difficulty(rec: dict) -> tuple[str, float, int]:
        qid = rec["qids"][0]
        return q_diff.get(qid, ""), q_acc.get(qid, float("nan")), n_ans.get(qid, 0)

    malignant = [rec for rec in by_sha.values() if rec["ground_truth"] == MALIGNANT]
    benign_pool = [
        rec for rec in by_sha.values() if rec["ground_truth"] == BENIGN and rec["sha256"] in w1000_sha
    ]
    missing_diff = [rec["sha256"] for rec in malignant + benign_pool if not difficulty(rec)[0]]
    if missing_diff:
        raise RuntimeError(f"{len(missing_diff)} images lack physician difficulty: {missing_diff[:3]}")

    n_benign = N_TOTAL - len(malignant)
    by_diff: dict[str, list[dict]] = defaultdict(list)
    for rec in benign_pool:
        by_diff[difficulty(rec)[0]].append(rec)
    quotas = _hamilton({d: len(by_diff[d]) for d in DIFF_ORDER}, n_benign)
    rng = random.Random(f"teach-bank-v2:benign:{seed}")
    benign: list[dict] = []
    dropped: list[dict] = []
    for d in DIFF_ORDER:
        pool = sorted(by_diff[d], key=lambda r: r["sha256"])
        rng.shuffle(pool)
        benign.extend(pool[: quotas[d]])
        dropped.extend(pool[quotas[d]:])

    # six cells, each sorted by physician accuracy (easiest first), then one continuous snake
    cells: list[dict] = []
    for group in (benign, malignant):
        for d in DIFF_ORDER:
            members = [r for r in group if difficulty(r)[0] == d]
            members.sort(key=lambda r: (-difficulty(r)[1], r["sha256"]))
            cells.extend(members)
    batch_of: dict[str, int] = {}
    for i, rec in enumerate(cells):
        lap, pos = divmod(i, N_BATCHES)
        batch_of[rec["sha256"]] = pos if lap % 2 == 0 else N_BATCHES - 1 - pos

    out_rows: list[dict] = []
    order_rng = random.Random(f"teach-bank-v2:order:{seed}")
    for b in range(N_BATCHES):
        members = sorted((r for r in cells if batch_of[r["sha256"]] == b), key=lambda r: r["sha256"])
        order_rng.shuffle(members)
        for pos, rec in enumerate(members):
            diff, acc, n = difficulty(rec)
            out_rows.append(
                {
                    "seq": len(out_rows) + 1,
                    "batch_index": b,
                    "batch_position": pos,
                    "phase": "training" if b < TRAINING_BATCHES else "test",
                    "w2000_question_ids": ";".join(str(q) for q in rec["qids"]),
                    "sha256": rec["sha256"],
                    "ground_truth": rec["ground_truth"],
                    "label": rec["label"],
                    "center": rec["center"],
                    "file": rec["file"],
                    "source_file_path": rec["source_file_path"],
                    "difficulty": diff,
                    "physician_acc": f"{acc:.4f}",
                    "n_physician_answers": n,
                    "in_w1000": int(rec["sha256"] in w1000_sha),
                }
            )

    batches = []
    for b in range(N_BATCHES):
        rs = [r for r in out_rows if r["batch_index"] == b]
        cell = Counter((r["label"], r["difficulty"]) for r in rs)
        batches.append(
            {
                "batch": b + 1,
                "phase": rs[0]["phase"],
                "n": len(rs),
                "malignant": sum(r["ground_truth"] == MALIGNANT for r in rs),
                "easy": sum(r["difficulty"] == "易" for r in rs),
                "mid": sum(r["difficulty"] == "中" for r in rs),
                "hard": sum(r["difficulty"] == "难" for r in rs),
                "cells": {f"{k[0]}|{k[1]}": v for k, v in sorted(cell.items())},
                "mean_physician_acc": round(statistics.fmean(float(r["physician_acc"]) for r in rs), 4),
            }
        )
    accs = [b["mean_physician_acc"] for b in batches]
    summary = {
        "seed": seed,
        "n_total": len(out_rows),
        "n_malignant": len(malignant),
        "n_benign": len(benign),
        "benign_pool_w1000": len(benign_pool),
        "benign_dropped": len(dropped),
        "benign_quota_by_difficulty": quotas,
        "benign_pool_by_difficulty": {d: len(by_diff[d]) for d in DIFF_ORDER},
        "malignant_by_difficulty": dict(Counter(difficulty(r)[0] for r in malignant)),
        "malignant_from_w1000": sum(r["sha256"] in w1000_sha for r in malignant),
        "batch_mean_acc_range": [min(accs), max(accs)],
        "batch_mean_acc_sd": round(statistics.pstdev(accs), 4),
        "training_mean_acc": round(
            statistics.fmean(float(r["physician_acc"]) for r in out_rows if r["phase"] == "training"), 4
        ),
        "test_mean_acc": round(
            statistics.fmean(float(r["physician_acc"]) for r in out_rows if r["phase"] == "test"), 4
        ),
        "batches": batches,
        "dropped_benign_sha256": sorted(r["sha256"] for r in dropped),
    }
    return {"rows": out_rows, "summary": summary}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)
    result = build(args.seed)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    manifest = args.out_dir / "manifest_v2.csv"
    with manifest.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(result["rows"][0].keys()))
        writer.writeheader()
        writer.writerows(result["rows"])
    (args.out_dir / "bank_v2_summary.json").write_text(
        json.dumps(result["summary"], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    s = result["summary"]
    print(json.dumps({k: v for k, v in s.items() if k not in ("batches", "dropped_benign_sha256")},
                     ensure_ascii=False, indent=2))
    for b in s["batches"]:
        print(b["batch"], b["phase"], b["n"], "M", b["malignant"], "E/M/H", b["easy"], b["mid"], b["hard"],
              "acc", b["mean_physician_acc"])
    print("->", manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
