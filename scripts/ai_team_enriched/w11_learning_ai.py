"""W11: Exploratory learning/time alignment with AI among production physicians."""

from __future__ import annotations

import csv
from collections import defaultdict
from io import StringIO
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.ai_team_enriched.common import (
    ANSWERS_EXPORT,
    STACK_SCORES,
    TABLES,
    apply_plot_style,
    ensure_dirs,
    read_csv_dicts,
    save_figure,
    update_manifest,
    write_csv,
    write_narrative,
)


def run() -> dict[str, Any]:
    """Batch-order alignment of physician answers with AI correctness (exploratory)."""
    ensure_dirs()
    if not ANSWERS_EXPORT.exists():
        update_manifest("W11", "partial", {"reason": "answers_export missing"})
        return {"status": "partial"}

    ai_map = {row["question_id"]: float(row["ai_bal_p1"]) for row in read_csv_dicts(STACK_SCORES)}
    with ANSWERS_EXPORT.open("rb") as handle:
        text = handle.read().replace(b"\x00", b"").decode("utf-8", errors="replace")
    raw = list(csv.DictReader(StringIO(text)))

    # dedupe
    best: dict[tuple[str, str], dict[str, str]] = {}
    for row in raw:
        qid = str(row.get("question_id") or "")
        user = row.get("username") or ""
        if qid not in ai_map or not user:
            continue
        if row.get("truth_binary") not in {"0", "1"}:
            continue
        try:
            score = float(row["doctor_malignancy_score"])
        except (KeyError, TypeError, ValueError):
            continue
        key = (user, qid)
        attempt = float(row.get("attempt_id") or 0)
        prev = best.get(key)
        if prev is None or attempt >= float(prev.get("attempt_id") or 0):
            best[key] = row

    records = []
    for (user, qid), row in best.items():
        try:
            batch = int(float(row.get("batch_index") or row.get("order_index") or 0))
        except ValueError:
            batch = 0
        score = float(row["doctor_malignancy_score"])
        truth = int(row["truth_binary"])
        ai = ai_map[qid]
        doc_pred = score > 0.5
        ai_p = ai >= 0.5
        doc_ok = (not abs(score - 0.5) < 1e-9) and (doc_pred == bool(truth))
        ai_ok = ai_p == bool(truth)
        agree = doc_pred == ai_p if abs(score - 0.5) >= 1e-9 else False
        records.append(
            {
                "username": user,
                "question_id": qid,
                "batch_index": batch,
                "doctor_correct": int(doc_ok),
                "ai_correct": int(ai_ok),
                "agree_with_ai": int(agree),
            }
        )

    # quintiles of within-physician order
    by_user: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_user[rec["username"]].append(rec)
    for _user, items in by_user.items():
        items.sort(key=lambda r: (r["batch_index"], r["question_id"]))
        n = len(items)
        for i, rec in enumerate(items):
            rec["within_order"] = i
            rec["order_quintile"] = min(4, int(5 * i / max(n, 1)))

    quint_rows = []
    for q in range(5):
        part = [r for r in records if r.get("order_quintile") == q]
        if not part:
            continue
        quint_rows.append(
            {
                "order_quintile": q,
                "n": len(part),
                "doctor_accuracy": float(np.mean([r["doctor_correct"] for r in part])),
                "ai_accuracy_on_same_cases": float(np.mean([r["ai_correct"] for r in part])),
                "agree_with_ai_rate": float(np.mean([r["agree_with_ai"] for r in part])),
            }
        )
    write_csv(TABLES / "learning_ai_alignment.csv", quint_rows)

    apply_plot_style(plt)
    fig, ax = plt.subplots(figsize=(5.6, 3.4), constrained_layout=True)
    if quint_rows:
        x = [r["order_quintile"] for r in quint_rows]
        ax.plot(x, [100 * r["doctor_accuracy"] for r in quint_rows], "o-", color="#4C72B0", label="Physician accuracy")
        ax.plot(x, [100 * r["agree_with_ai_rate"] for r in quint_rows], "s-", color="#E69F00", label="Agree with AI direction")
        ax.plot(
            x,
            [100 * r["ai_accuracy_on_same_cases"] for r in quint_rows],
            "--",
            color="#C44E52",
            label="AI accuracy (same cases)",
        )
    ax.set_xlabel("Within-physician order quintile (0=early, 4=late)")
    ax.set_ylabel("Rate (%)")
    ax.set_title("Exploratory: learning curve vs AI alignment")
    ax.legend(fontsize=7)
    paths = save_figure(fig, "fig_learning_ai_interaction")
    plt.close(fig)

    early = quint_rows[0] if quint_rows else None
    late = quint_rows[-1] if quint_rows else None
    zh = (
        "本分析为探索性、非预注册。"
        + (
            f"按医生内部作答顺序五分位，早期同意 AI 方向比例 {100*early['agree_with_ai_rate']:.1f}%、"
            f"准确率 {100*early['doctor_accuracy']:.1f}%；晚期同意 {100*late['agree_with_ai_rate']:.1f}%、"
            f"准确率 {100*late['doctor_accuracy']:.1f}%。"
            if early and late
            else "数据不足以形成五分位曲线。"
        )
        + "结果可能混杂病例难度与批次构成，不能直接解释为“学会模仿 AI”。"
    )
    en = (
        "Exploratory, not pre-registered. "
        + (
            f"By within-physician order quintiles, early AI-direction agreement is {100*early['agree_with_ai_rate']:.1f}% "
            f"with accuracy {100*early['doctor_accuracy']:.1f}%; late agreement {100*late['agree_with_ai_rate']:.1f}% "
            f"with accuracy {100*late['doctor_accuracy']:.1f}%. "
            if early and late
            else "Insufficient data for quintile curves. "
        )
        + "Batch composition and difficulty may confound any apparent learning; do not interpret as causal imitation of AI."
    )
    write_narrative("learning_ai", zh, en)
    details = {
        "n_records": len(records),
        "n_physicians": len(by_user),
        "quintiles": quint_rows,
        "figures": [str(p) for p in paths],
        "exploratory": True,
    }
    update_manifest("W11", "ok", details)
    return details


if __name__ == "__main__":
    print(run())
