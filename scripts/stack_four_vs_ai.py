# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas", "numpy", "scikit-learn", "h2o"]
# ///
"""Four-physician stacking strategies vs AI (bal_gbm45 + model61) on Web-2000."""

from __future__ import annotations

import csv
import json
import os
import sys
from collections import Counter
from pathlib import Path

os.environ.setdefault("TEMP", r"C:\h2o_tmp")
os.environ.setdefault("TMP", r"C:\h2o_tmp")

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services.attempt_metrics import AnswerMetricRow, summarize_attempt_metrics  # noqa: E402
from app.services.fna import (  # noqa: E402
    ANSWER_CERTAIN_BENIGN,
    ANSWER_CERTAIN_MALIGNANT,
    ANSWER_LIKELY_BENIGN,
    ANSWER_LIKELY_MALIGNANT,
    ANSWER_UNCERTAIN,
    MALIGNANCY_SCORE_BY_ANSWER,
    malignancy_score_for,
)

TARGETS = ["赵华", "霍媛媛", "袁莉", "范萍"]
SCORE_TO_ANSWER = {
    0.0: ANSWER_CERTAIN_BENIGN,
    0.3: ANSWER_LIKELY_BENIGN,
    0.5: ANSWER_UNCERTAIN,
    0.7: ANSWER_LIKELY_MALIGNANT,
    1.0: ANSWER_CERTAIN_MALIGNANT,
}
ANSWER_ORDER = [
    ANSWER_CERTAIN_BENIGN,
    ANSWER_LIKELY_BENIGN,
    ANSWER_UNCERTAIN,
    ANSWER_LIKELY_MALIGNANT,
    ANSWER_CERTAIN_MALIGNANT,
]

ALL45 = (
    [f"a{i}" for i in range(1, 17)]
    + [f"b{i}" for i in range(1, 17)]
    + [f"e{i}" for i in range(1, 14)]
)
GBM36 = [
    "a1", "a3", "a4", "a5", "a6", "a7", "a10", "a11", "a12", "a13", "a14", "a15", "a16",
    "b1", "b2", "b3", "b4", "b5", "b8", "b9", "b10", "b11", "b12", "b13", "b14", "b15",
    "e1", "e2", "e3", "e4", "e6", "e7", "e8", "e9", "e10", "e11",
]

ANSWERS_CANDIDATES = [
    ROOT / ".tmp" / "answers_with_updated_at.csv",
    ROOT / ".tmp" / "answers_dl.csv",
    ROOT / ".tmp" / "answers_export.csv",
]
MERGED = ROOT / ".tmp" / "rescore_45dim" / "merged_features_for_gbm.csv"
BAL_MODEL = ROOT / ".tmp" / "h2o_retrain_boosted" / "model" / "bal_gbm45"
MODEL61_CANDIDATES = [
    Path(r"C:\h2o_tmp\gbm_model_61"),
    Path(r"D:\Desktop\项目\FNA\models\GBM_grid_1_AutoML_1_20251209_00134_model_61"),
    ROOT / ".tmp" / "h2o_retrain_12k" / "model" / "gbm_12k_for_web2000",
]
OUT_SCORES = ROOT / ".tmp" / "stack_four_ai_scores.csv"
OUT_METRICS_JSON = ROOT / ".tmp" / "stack_four_metrics.json"
OUT_METRICS_CSV = ROOT / "output" / "stack_four_vs_ai_metrics.csv"
REF_BAL_JSON = ROOT / ".tmp" / "ai_2000_metrics_bal_gbm45.json"

STACK_CANDIDATES = [
    "SoftMean",
    "SoftMedian",
    "MajVote5",
    "BinMaj",
    "MaxConf",
    "TrimMean",
]


def find_answers() -> Path:
    for path in ANSWERS_CANDIDATES:
        if path.exists() and path.stat().st_size > 1000:
            return path
    raise SystemExit("缺少 answers CSV")


def find_model61() -> Path:
    for path in MODEL61_CANDIDATES:
        if path.exists():
            return path
    raise SystemExit(f"找不到 model61，候选: {MODEL61_CANDIDATES}")


def nearest_answer(score: float) -> str:
    best = min(SCORE_TO_ANSWER, key=lambda s: abs(s - score))
    return SCORE_TO_ANSWER[best]


def score_to_gt(truth: int) -> str:
    return ANSWER_CERTAIN_MALIGNANT if int(truth) == 1 else ANSWER_CERTAIN_BENIGN


def metrics_from_scores(
    y: np.ndarray,
    scores: np.ndarray,
    *,
    threshold: float = 0.5,
    answers: list[str] | None = None,
) -> dict:
    """Binary metrics at threshold; optional FNA answer texts for uncertain-aware Acc."""
    y = np.asarray(y, dtype=int)
    scores = np.asarray(scores, dtype=float)
    if answers is not None:
        rows = [
            AnswerMetricRow(answer_text=a, ground_truth=score_to_gt(t))
            for a, t in zip(answers, y, strict=True)
        ]
        m = summarize_attempt_metrics(rows)
        return {
            "n": int(len(y)),
            "benign": int((y == 0).sum()),
            "malignant": int((y == 1).sum()),
            "auc": m.auc,
            "accuracy": m.accuracy,
            "sensitivity": m.sensitivity,
            "specificity": m.specificity,
            "ppv": m.ppv,
            "npv": m.npv,
            "uncertain": m.uncertain,
        }

    # continuous / AI path: exclude exact 0.5 from confusion (treat as abstain)
    mask = ~np.isclose(scores, 0.5)
    y_bin = y[mask]
    pred = (scores[mask] >= threshold).astype(int)
    if len(y_bin) == 0:
        tn = fp = fn = tp = 0
    else:
        tn, fp, fn, tp = confusion_matrix(y_bin, pred, labels=[0, 1]).ravel()
    auc = float(roc_auc_score(y, scores)) if len(set(y.tolist())) > 1 else None
    return {
        "n": int(len(y)),
        "benign": int((y == 0).sum()),
        "malignant": int((y == 1).sum()),
        "auc": auc,
        "accuracy": float(accuracy_score(y_bin, pred)) if len(y_bin) else None,
        "sensitivity": float(tp / (tp + fn)) if (tp + fn) else None,
        "specificity": float(tn / (tn + fp)) if (tn + fp) else None,
        "ppv": float(tp / (tp + fp)) if (tp + fp) else None,
        "npv": float(tn / (tn + fn)) if (tn + fn) else None,
        "uncertain": int((~mask).sum()),
    }


def load_four_answers(path: Path) -> pd.DataFrame:
    """Wide table: question_id, truth, answer per doctor, score per doctor."""
    by_q: dict[int, dict] = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            name = (row.get("display_name") or "").strip()
            if name not in TARGETS:
                continue
            qid = int(row["question_id"])
            ans = (row.get("answer_text") or "").strip()
            score = malignancy_score_for(ans)
            if score is None:
                continue
            tb = row.get("truth_binary")
            if tb not in ("0", "1"):
                gt = (row.get("ground_truth") or "").strip()
                if gt == ANSWER_CERTAIN_MALIGNANT:
                    tb = "1"
                elif gt == ANSWER_CERTAIN_BENIGN:
                    tb = "0"
                else:
                    continue
            slot = by_q.setdefault(
                qid,
                {"question_id": qid, "truth": int(tb), "answers": {}, "scores": {}},
            )
            slot["answers"][name] = ans
            slot["scores"][name] = float(score)
            slot["truth"] = int(tb)

    rows = []
    for qid, slot in sorted(by_q.items()):
        if len(slot["answers"]) != 4:
            continue
        rec = {"question_id": qid, "truth": slot["truth"]}
        for name in TARGETS:
            rec[f"ans_{name}"] = slot["answers"][name]
            rec[f"s_{name}"] = slot["scores"][name]
        rows.append(rec)
    df = pd.DataFrame(rows)
    print(f"[doctors] common questions={len(df)} from {path.name}")
    return df


def apply_strategies(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    score_cols = [f"s_{n}" for n in TARGETS]
    ans_cols = [f"ans_{n}" for n in TARGETS]
    S = out[score_cols].to_numpy(dtype=float)
    A = out[ans_cols].to_numpy(dtype=object)
    y = out["truth"].to_numpy(dtype=int)

    soft_mean = S.mean(axis=1)
    soft_median = np.median(S, axis=1)
    # trimmed mean: drop min and max
    s_sorted = np.sort(S, axis=1)
    trim_mean = s_sorted[:, 1:3].mean(axis=1)

    maj_ans = []
    maj_score = []
    for row in A:
        counts = Counter(row)
        top = counts.most_common()
        if len(top) >= 2 and top[0][1] == top[1][1]:
            # tie → mean of tied answers' scores
            tied = {a for a, c in top if c == top[0][1]}
            sc = float(np.mean([MALIGNANCY_SCORE_BY_ANSWER[a] for a in tied]))
            maj_score.append(sc)
            maj_ans.append(nearest_answer(sc))
        else:
            winner = top[0][0]
            maj_ans.append(winner)
            maj_score.append(float(MALIGNANCY_SCORE_BY_ANSWER[winner]))

    bin_scores = []
    for _row_s, row_a in zip(S, A, strict=True):
        mal = ben = 0
        for a in row_a:
            if a == ANSWER_UNCERTAIN:
                continue
            if a in (ANSWER_LIKELY_MALIGNANT, ANSWER_CERTAIN_MALIGNANT):
                mal += 1
            elif a in (ANSWER_LIKELY_BENIGN, ANSWER_CERTAIN_BENIGN):
                ben += 1
        if mal + ben == 0:
            bin_scores.append(0.5)
        else:
            bin_scores.append(mal / (mal + ben))

    max_conf = []
    for row in S:
        # furthest from 0.5; ties → higher score
        dist = np.abs(row - 0.5)
        idx = int(np.argmax(dist + row * 1e-6))
        max_conf.append(float(row[idx]))

    unanimous = []
    for row_s, row_a in zip(S, A, strict=True):
        if len(set(row_a)) == 1:
            unanimous.append(float(row_s[0]))
        else:
            unanimous.append(0.5)

    oracle = []
    for row_s, truth in zip(S, y, strict=True):
        target = 1.0 if truth == 1 else 0.0
        idx = int(np.argmin(np.abs(row_s - target)))
        oracle.append(float(row_s[idx]))

    out["SoftMean"] = soft_mean
    out["SoftMedian"] = soft_median
    out["MajVote5"] = maj_score
    out["MajVote5_ans"] = maj_ans
    out["BinMaj"] = bin_scores
    out["MaxConf"] = max_conf
    out["TrimMean"] = trim_mean
    out["Unanimous"] = unanimous
    out["OracleBest"] = oracle
    for name in TARGETS:
        out[f"Ind_{name}"] = out[f"s_{name}"]
    return out


_H2O_READY = False


def _ensure_h2o():
    """Connect or start H2O; avoid h2o.init log UTF-8 crash on Chinese Windows."""
    global _H2O_READY
    import subprocess
    import time
    import urllib.request

    import h2o

    if _H2O_READY:
        return h2o

    for port in range(54321, 54340):
        try:
            h2o.connect(
                url=f"http://127.0.0.1:{port}",
                strict_version_check=False,
                verbose=False,
            )
            print(f"[h2o] connected :{port}")
            _H2O_READY = True
            return h2o
        except Exception:
            continue

    jar = Path(h2o.__file__).resolve().parent / "backend" / "bin" / "h2o.jar"
    if not jar.exists():
        raise SystemExit(f"找不到 h2o.jar: {jar}")
    ice = Path(r"C:\h2o_tmp")
    ice.mkdir(parents=True, exist_ok=True)
    port = 54321
    log = ice / "h2o_manual_stdout.log"
    err = ice / "h2o_manual_stderr.log"
    print(f"[h2o] launching jar on :{port}")
    with log.open("wb") as out, err.open("wb") as errf:
        subprocess.Popen(
            [
                "java",
                "-Xmx4g",
                "-jar",
                str(jar),
                "-port",
                str(port),
                "-ice_root",
                str(ice),
                "-name",
                "stack_four",
            ],
            stdout=out,
            stderr=errf,
            cwd=str(ice),
        )
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/3/Cloud", timeout=2)
            break
        except Exception:
            time.sleep(1)
    else:
        raise SystemExit(f"H2O 未能在 :{port} 就绪，见 {err}")
    h2o.connect(url=f"http://127.0.0.1:{port}", strict_version_check=False, verbose=False)
    _H2O_READY = True
    print(f"[h2o] connected after manual launch :{port}")
    return h2o


def h2o_predict(features: pd.DataFrame, model_path: Path, feat_cols: list[str]) -> np.ndarray:
    h2o = _ensure_h2o()
    from h2o.frame import H2OFrame

    if not model_path.exists():
        raise SystemExit(f"模型不存在: {model_path}")
    model = h2o.load_model(str(model_path))
    missing = [c for c in feat_cols if c not in features.columns]
    if missing:
        raise SystemExit(f"特征缺失 {missing[:5]}... for {model_path.name}")
    frame = features[feat_cols].copy()
    for c in feat_cols:
        frame[c] = pd.to_numeric(frame[c], errors="coerce")
    if frame[feat_cols].isna().any().any():
        n_bad = int(frame[feat_cols].isna().any(axis=1).sum())
        print(f"[warn] {model_path.name}: {n_bad} rows have NA; fill column median")
        frame[feat_cols] = frame[feat_cols].fillna(frame[feat_cols].median(numeric_only=True))
        frame[feat_cols] = frame[feat_cols].fillna(0.0)
    hf = H2OFrame(frame[feat_cols])
    pred = model.predict(hf).as_data_frame()
    if "p1" in pred.columns:
        return pred["p1"].to_numpy(dtype=float)
    return pred.iloc[:, -1].to_numpy(dtype=float)


def main() -> int:
    answers_path = find_answers()
    doctors = load_four_answers(answers_path)
    stacked = apply_strategies(doctors)

    if not MERGED.exists():
        raise SystemExit(f"缺少特征文件: {MERGED}")
    feats = pd.read_csv(MERGED)
    for c in ALL45:
        if c not in feats.columns:
            feats[c] = np.nan
        feats[c] = pd.to_numeric(feats[c], errors="coerce")
    feats["question_id"] = feats["question_id"].astype(int)
    feats["truth"] = pd.to_numeric(feats["truth"], errors="coerce").astype(int)

    merged = stacked.merge(
        feats[["question_id", "truth"] + ALL45],
        on="question_id",
        how="inner",
        suffixes=("", "_feat"),
    )
    # prefer doctor truth
    if "truth_feat" in merged.columns:
        # consistency check
        disagree = int((merged["truth"] != merged["truth_feat"]).sum())
        if disagree:
            print(f"[warn] truth disagree doctor vs feat: {disagree}")
        merged = merged.drop(columns=["truth_feat"])
    print(f"[merge] n={len(merged)}")
    if len(merged) < 1900:
        raise SystemExit(f"对齐后题数过少: {len(merged)}")

    print(f"[h2o] loading bal_gbm45 from {BAL_MODEL}")
    ai_bal = h2o_predict(merged, BAL_MODEL, ALL45)
    merged["ai_bal_p1"] = ai_bal

    m61_path = find_model61()
    print(f"[h2o] loading model61 from {m61_path}")
    ai_m61 = h2o_predict(merged, m61_path, GBM36)
    merged["ai_m61_p1"] = ai_m61

    y = merged["truth"].to_numpy(dtype=int)
    metrics: dict[str, dict] = {}

    # individuals
    for name in TARGETS:
        answers = merged[f"ans_{name}"].tolist()
        scores = merged[f"s_{name}"].to_numpy(dtype=float)
        metrics[f"Ind_{name}"] = metrics_from_scores(y, scores, answers=answers)
        metrics[f"Ind_{name}"]["kind"] = "individual"

    # stacking
    for key in STACK_CANDIDATES + ["Unanimous", "OracleBest"]:
        scores = merged[key].to_numpy(dtype=float)
        if key == "MajVote5":
            metrics[key] = metrics_from_scores(
                y, scores, answers=merged["MajVote5_ans"].tolist()
            )
        else:
            # map continuous → nearest answer for Acc that matches FNA direction when useful
            # but plan: threshold 0.5 for hard call; use continuous metrics
            metrics[key] = metrics_from_scores(y, scores)
        metrics[key]["kind"] = "oracle" if key == "OracleBest" else "stacking"

    metrics["AI_bal_gbm45"] = metrics_from_scores(y, merged["ai_bal_p1"].to_numpy())
    metrics["AI_bal_gbm45"]["kind"] = "ai"
    metrics["AI_model61"] = metrics_from_scores(y, merged["ai_m61_p1"].to_numpy())
    metrics["AI_model61"]["kind"] = "ai"

    # Stack-best among deployable stacking (no Oracle)
    best_name = max(STACK_CANDIDATES, key=lambda k: metrics[k]["auc"] or 0.0)
    metrics["StackBest"] = {**metrics[best_name], "kind": "stacking", "source": best_name}

    # export scores
    score_cols = (
        ["question_id", "truth", "ai_bal_p1", "ai_m61_p1"]
        + [f"s_{n}" for n in TARGETS]
        + STACK_CANDIDATES
        + ["Unanimous", "OracleBest"]
    )
    OUT_SCORES.parent.mkdir(parents=True, exist_ok=True)
    merged[score_cols].to_csv(OUT_SCORES, index=False)
    print(f"[ok] {OUT_SCORES}")

    payload = {
        "n": int(len(merged)),
        "targets": TARGETS,
        "stack_best": best_name,
        "metrics": metrics,
        "notes": (
            "Four physicians treated as one stacked reader unit (non-independent). "
            "AI_bal_gbm45: decontam 45-dim balance_classes. "
            "OracleBest is label-peeking upper bound only."
        ),
    }
    if REF_BAL_JSON.exists():
        ref = json.loads(REF_BAL_JSON.read_text(encoding="utf-8"))
        payload["ref_bal_auc"] = ref.get("auc")
        bal_auc = metrics["AI_bal_gbm45"]["auc"]
        print(f"[check] bal AUC now={bal_auc:.4f} ref={ref.get('auc')}")
        if bal_auc is not None and ref.get("auc") is not None:
            if abs(bal_auc - float(ref["auc"])) > 0.02:
                print("[warn] bal AUC differs from reference by >0.02")

    OUT_METRICS_JSON.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[ok] {OUT_METRICS_JSON}")

    OUT_METRICS_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_METRICS_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "name",
                "kind",
                "n",
                "accuracy",
                "auc",
                "sensitivity",
                "specificity",
                "ppv",
                "npv",
                "uncertain",
                "source",
            ]
        )
        order = (
            [f"Ind_{n}" for n in TARGETS]
            + STACK_CANDIDATES
            + ["Unanimous", "StackBest", "AI_bal_gbm45", "AI_model61", "OracleBest"]
        )
        for name in order:
            m = metrics[name]
            w.writerow(
                [
                    name,
                    m.get("kind", ""),
                    m.get("n", ""),
                    m.get("accuracy", ""),
                    m.get("auc", ""),
                    m.get("sensitivity", ""),
                    m.get("specificity", ""),
                    m.get("ppv", ""),
                    m.get("npv", ""),
                    m.get("uncertain", ""),
                    m.get("source", ""),
                ]
            )
    print(f"[ok] {OUT_METRICS_CSV}")

    print("\n=== summary (AUC) ===")
    for name in order:
        auc = metrics[name].get("auc")
        print(f"  {name:20s} AUC={auc:.4f}" if auc is not None else f"  {name}: AUC=None")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
