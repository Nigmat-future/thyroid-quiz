# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas", "numpy", "scikit-learn"]
# ///
"""B 类校正：用带标签的 API 重评特征重新拟合校正模型，交叉验证评估 pooled AUC。

对比：
- 现状：预训练 GBM 直接打分（domain mismatch）
- 分层 5 折 OOF（乐观：可能借到中心线索）
- 按中心 GroupKFold OOF（诚实的跨中心泛化）
- 备选特征集：36 维 GBM 子集 / 全 45 维 / +预训练 p1
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold, StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
MERGED = ROOT / ".tmp" / "rescore_45dim" / "merged_features_for_gbm.csv"
P1_JSON = ROOT / ".tmp" / "ai_auc_breakdown.json"  # not required
OUT = ROOT / ".tmp" / "recalibrate_ai_auc.json"

ALL_A = [f"a{i}" for i in range(1, 17)]
ALL_B = [f"b{i}" for i in range(1, 17)]
ALL_E = [f"e{i}" for i in range(1, 14)]
ALL45 = ALL_A + ALL_B + ALL_E
GBM36 = [
    "a1", "a3", "a4", "a5", "a6", "a7", "a10", "a11", "a12", "a13", "a14", "a15", "a16",
    "b1", "b2", "b3", "b4", "b5", "b8", "b9", "b10", "b11", "b12", "b13", "b14", "b15",
    "e1", "e2", "e3", "e4", "e6", "e7", "e8", "e9", "e10", "e11",
]


def oof_auc(model_factory, X, y, groups=None, n_splits=5, seed=0) -> tuple[float, np.ndarray]:
    oof = np.zeros(len(y), dtype=float)
    if groups is not None:
        splitter = GroupKFold(n_splits=n_splits)
        split_iter = splitter.split(X, y, groups)
    else:
        splitter = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
        split_iter = splitter.split(X, y)
    for tr, te in split_iter:
        if len(set(y[tr].tolist())) < 2:
            oof[te] = np.nan
            continue
        m = model_factory()
        m.fit(X[tr], y[tr])
        oof[te] = m.predict_proba(X[te])[:, 1]
    mask = ~np.isnan(oof)
    auc = float(roc_auc_score(y[mask], oof[mask])) if len(set(y[mask].tolist())) > 1 else None
    return auc, oof


def main() -> int:
    df = pd.read_csv(MERGED, encoding="utf-8-sig")
    for c in ALL45:
        if c not in df.columns:
            df[c] = np.nan
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["truth"] = df["truth"].astype(int)

    y = df["truth"].values
    centers = df["center"].values

    def logreg():
        return make_pipeline(
            StandardScaler(),
            LogisticRegression(max_iter=2000, C=1.0, class_weight="balanced"),
        )

    def hgb():
        return HistGradientBoostingClassifier(
            max_depth=3, learning_rate=0.05, max_iter=400,
            l2_regularization=1.0, random_state=0,
        )

    feature_sets = {"gbm36": GBM36, "all45": ALL45}
    models = {"logreg": logreg, "hgb": hgb}

    results: dict = {"n": int(len(df)), "mal": int((y == 1).sum()), "ben": int((y == 0).sum())}
    for fs_name, feats in feature_sets.items():
        Xdf = df[feats].copy()
        Xdf = Xdf.fillna(Xdf.median(numeric_only=True))
        X = Xdf.values
        for m_name, factory in models.items():
            strat_auc, _ = oof_auc(factory, X, y, groups=None, n_splits=5)
            group_auc, _ = oof_auc(factory, X, y, groups=centers, n_splits=len(set(centers.tolist())))
            results[f"{fs_name}|{m_name}"] = {
                "stratified5_oof_auc": strat_auc,
                "groupby_center_oof_auc": group_auc,
            }
            print(f"{fs_name:6s} {m_name:7s} strat5={strat_auc:.4f} group_center={group_auc if group_auc is None else round(group_auc,4)}")

    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n" + json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
