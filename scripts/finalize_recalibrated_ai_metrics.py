# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas", "numpy", "scikit-learn", "openpyxl"]
# ///
"""B-① 定稿：36 维 logistic 重标定，5 折 OOF 指标 + Excel。含跨中心 GroupKFold 诚实对照。"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, roc_auc_score
from sklearn.model_selection import GroupKFold, StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
MERGED = ROOT / ".tmp" / "rescore_45dim" / "merged_features_for_gbm.csv"
OUT_JSON = ROOT / ".tmp" / "ai_2000_metrics_recalibrated.json"
OUT_XLSX = ROOT / "output" / "physician_metrics" / "AI_2000_metrics_recalibrated.xlsx"

GBM36 = [
    "a1", "a3", "a4", "a5", "a6", "a7", "a10", "a11", "a12", "a13", "a14", "a15", "a16",
    "b1", "b2", "b3", "b4", "b5", "b8", "b9", "b10", "b11", "b12", "b13", "b14", "b15",
    "e1", "e2", "e3", "e4", "e6", "e7", "e8", "e9", "e10", "e11",
]


def model_factory():
    return make_pipeline(
        StandardScaler(),
        LogisticRegression(max_iter=2000, C=1.0, class_weight="balanced"),
    )


def metrics_at(y, p, thr):
    yhat = (p >= thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, yhat, labels=[0, 1]).ravel()
    return {
        "threshold": float(thr),
        "accuracy": float(accuracy_score(y, yhat)),
        "sensitivity": float(tp / (tp + fn)) if (tp + fn) else None,
        "specificity": float(tn / (tn + fp)) if (tn + fp) else None,
        "ppv": float(tp / (tp + fp)) if (tp + fp) else None,
        "npv": float(tn / (tn + fn)) if (tn + fn) else None,
    }


def main() -> int:
    df = pd.read_csv(MERGED, encoding="utf-8-sig")
    for c in GBM36:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["truth"] = df["truth"].astype(int)
    X = df[GBM36].fillna(df[GBM36].median(numeric_only=True)).values
    y = df["truth"].values
    centers = df["center"].values

    # stratified 5-fold OOF (primary within-cohort recalibrated)
    oof = np.full(len(y), np.nan)
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=0)
    for tr, te in skf.split(X, y):
        m = model_factory()
        m.fit(X[tr], y[tr])
        oof[te] = m.predict_proba(X[te])[:, 1]
    auc = float(roc_auc_score(y, oof))

    # honest cross-center generalization
    gkf = GroupKFold(n_splits=len(set(centers.tolist())))
    oof_g = np.full(len(y), np.nan)
    for tr, te in gkf.split(X, y, centers):
        if len(set(y[tr].tolist())) < 2:
            continue
        m = model_factory()
        m.fit(X[tr], y[tr])
        oof_g[te] = m.predict_proba(X[te])[:, 1]
    mask = ~np.isnan(oof_g)
    auc_group = float(roc_auc_score(y[mask], oof_g[mask])) if len(set(y[mask].tolist())) > 1 else None

    # Youden threshold on OOF
    from sklearn.metrics import roc_curve
    fpr, tpr, thr = roc_curve(y, oof)
    youden = thr[int(np.argmax(tpr - fpr))]

    result = {
        "method": "B-① 36维 logistic 重标定 (StratifiedKFold=5 OOF)",
        "n": int(len(y)),
        "malignant": int((y == 1).sum()),
        "benign": int((y == 0).sum()),
        "auc_stratified5_oof": auc,
        "auc_groupby_center_oof": auc_group,
        "at_0.5": metrics_at(y, oof, 0.5),
        "at_youden": metrics_at(y, oof, youden),
        "caveat": "类别≈中心，分层CV含中心指纹；跨中心GroupKFold=%.3f 才是纯判别力" % (auc_group or 0),
    }
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    wb = Workbook()
    ws = wb.active
    ws.title = "AI重标定_2000"
    for k, v in result.items():
        ws.append([k, json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v])
    OUT_XLSX.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT_XLSX)

    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"-> {OUT_XLSX}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
