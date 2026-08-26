# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas", "numpy", "scikit-learn", "h2o"]
# ///
"""用原始研究评分、按 Web-2000 的中心/类别构成拼 pooled AUC，作为 B 路（提升分数质量）的真实天花板。

Web-2000 构成：
- 南昌: 全恶性
- 重庆: 混合 (两类)
- 九江/福建/苏州/赣人民/赣医: 全良性
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
FNA = Path(r"D:\Desktop\项目\FNA")
SCORE = FNA / "所有的评分数据"
OUT = ROOT / ".tmp" / "web_composition_ceiling.json"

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
    "重庆": "consequence", "福建": "consequence", "赣人民": "consequence.x",
    "赣医": "consequence", "九江": "GROUP", "南昌": "GROUP", "苏州": "consequence.x",
}
# Web-2000 每中心保留的类别（None=两类都保留）
WEB_KEEP = {
    "南昌": 1, "重庆": None, "九江": 0, "福建": 0, "苏州": 0, "赣人民": 0, "赣医": 0,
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
            for alt in ("GROUP", "consequence", "consequence.x", "consequence.y"):
                if alt in df.columns:
                    lc = alt
                    break
        df = df.rename(columns={lc: "truth"})
        df["truth"] = pd.to_numeric(df["truth"], errors="coerce")
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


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

    parts = []
    for center, keep in WEB_KEEP.items():
        df = load_center(center)
        for c in GBM_FEATS:
            if c not in df.columns:
                df[c] = np.nan
            df[c] = pd.to_numeric(df[c], errors="coerce")
        d = df.dropna(subset=GBM_FEATS + ["truth"]).copy()
        d["truth"] = d["truth"].astype(int)
        if keep is not None:
            d = d[d["truth"] == keep].copy()
        pred = model.predict(H2OFrame(d[feat])).as_data_frame()
        d["p1"] = pred["p1"].values if "p1" in pred.columns else pred.iloc[:, -1].values
        d["center"] = center
        parts.append(d[["center", "truth", "p1"]])

    pooled = pd.concat(parts, ignore_index=True)
    y = pooled["truth"].values
    out = {
        "pooled_web_composition_original_scores": {
            "n": int(len(pooled)),
            "mal": int((y == 1).sum()),
            "ben": int((y == 0).sum()),
            "auc": safe_auc(y, pooled["p1"].values),
        },
        "by_center": {},
    }
    for center, g in pooled.groupby("center"):
        yy = g["truth"].values
        out["by_center"][center] = {
            "n": int(len(g)), "mal": int((yy == 1).sum()), "ben": int((yy == 0).sum()),
            "p1_mean": float(g["p1"].mean()),
        }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
