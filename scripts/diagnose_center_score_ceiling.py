# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas", "scikit-learn", "h2o"]
# ///
"""对每个中心的原始研究评分 CSV 跑 GBM，得到 honest-score 的 AUC 上限，与 API 重评对比。"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
FNA = Path(r"D:\Desktop\项目\FNA")
SCORE = FNA / "所有的评分数据"
OUT = ROOT / ".tmp" / "center_score_ceiling.json"

CENTER_SCORE_FILES = {
    "重庆": ["C-stID_chongqing_shaitu_gemini2.5（重庆）.csv"],
    "福建": ["C筛选后12.8-fujian_三合一（福建）.csv"],
    "赣人民": [
        "C-st-12.8-meanID-ganrenminold_4o+4.1（赣人民老图）.csv",
        "C-stID_ganrenminnew_gemini2.5（赣人民新）.csv",
    ],
    "赣医": ["st-meanID-all（主中心）.csv"],
    "九江": ["C-st-meanID-11.21_jiujiang（九江）.csv"],
    "南昌": ["st-mean2.5_nanchang_4o+4.1（南昌-赣医阴性对照）.csv"],
    "苏州": ["C-stID_suzhou_shaitu_gemini2.5_2（苏州).csv"],
}
LABEL_COL = {
    "重庆": "consequence",
    "福建": "consequence",
    "赣人民": "consequence.x",
    "赣医": "consequence",
    "九江": "GROUP",
    "南昌": "GROUP",
    "苏州": "consequence.x",
}
GBM_FEATS = [
    "a1", "a3", "a4", "a5", "a6", "a7", "a10", "a11", "a12", "a13", "a14", "a15", "a16",
    "b1", "b2", "b3", "b4", "b5", "b8", "b9", "b10", "b11", "b12", "b13", "b14", "b15",
    "e1", "e2", "e3", "e4", "e6", "e7", "e8", "e9", "e10", "e11",
]


def safe_auc(y, p):
    y = np.asarray(y)
    if len(set(y.tolist())) < 2:
        return None
    return float(roc_auc_score(y, p))


def load_center(center: str) -> pd.DataFrame:
    frames = []
    for fn in CENTER_SCORE_FILES[center]:
        df = pd.read_csv(SCORE / fn)
        lc = LABEL_COL[center]
        if lc not in df.columns:
            # try alternates
            for alt in ("GROUP", "consequence", "consequence.x", "consequence.y"):
                if alt in df.columns:
                    lc = alt
                    break
        df = df.rename(columns={lc: "truth"})
        df["truth"] = pd.to_numeric(df["truth"], errors="coerce")
        frames.append(df)
    out = pd.concat(frames, ignore_index=True)
    return out


def main() -> int:
    import h2o
    from h2o import H2OFrame

    for port in range(54321, 54340):
        try:
            h2o.connect(url=f"http://127.0.0.1:{port}", verbose=False)
            break
        except Exception:
            pass
    model = h2o.load_model(str(FNA / "models" / "GBM_grid_1_AutoML_1_20251209_00134_model_61"))
    feat = [n for n in model._model_json["output"]["names"] if n != "GROUP"]

    results = {}
    pooled_frames = []
    for center in CENTER_SCORE_FILES:
        try:
            df = load_center(center)
        except Exception as e:
            results[center] = {"error": str(e)}
            continue
        for c in GBM_FEATS:
            if c not in df.columns:
                df[c] = np.nan
            df[c] = pd.to_numeric(df[c], errors="coerce")
        d = df.dropna(subset=GBM_FEATS + ["truth"]).copy()
        if d.empty:
            results[center] = {"error": "no rows after dropna"}
            continue
        pred = model.predict(H2OFrame(d[feat])).as_data_frame()
        d["p1"] = pred["p1"].values if "p1" in pred.columns else pred.iloc[:, -1].values
        d["center"] = center
        pooled_frames.append(d[["center", "truth", "p1"]])
        y = d["truth"].astype(int).values
        results[center] = {
            "n": int(len(d)),
            "mal": int((y == 1).sum()),
            "ben": int((y == 0).sum()),
            "auc": safe_auc(y, d["p1"].values),
            "p1_mean_mal": float(d.loc[d["truth"] == 1, "p1"].mean()) if (y == 1).any() else None,
            "p1_mean_ben": float(d.loc[d["truth"] == 0, "p1"].mean()) if (y == 0).any() else None,
        }

    pooled = pd.concat(pooled_frames, ignore_index=True)
    yy = pooled["truth"].astype(int).values
    summary = {
        "by_center_original_scores": results,
        "pooled_all_centers_original": {
            "n": int(len(pooled)),
            "mal": int((yy == 1).sum()),
            "ben": int((yy == 0).sum()),
            "auc": safe_auc(yy, pooled["p1"].values),
        },
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
