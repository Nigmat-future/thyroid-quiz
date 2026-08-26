# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas", "scikit-learn", "h2o"]
# ///
"""对 merged 2000 行逐行 GBM 预测，按 center/source/truth 拆解 pooled vs per-center AUC。"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
FNA = Path(r"D:\Desktop\项目\FNA")
MERGED = ROOT / ".tmp" / "rescore_45dim" / "merged_features_for_gbm.csv"
OUT = ROOT / ".tmp" / "ai_auc_breakdown.json"

GBM_FEATS = [
    "a1", "a3", "a4", "a5", "a6", "a7", "a10", "a11", "a12", "a13", "a14", "a15", "a16",
    "b1", "b2", "b3", "b4", "b5", "b8", "b9", "b10", "b11", "b12", "b13", "b14", "b15",
    "e1", "e2", "e3", "e4", "e6", "e7", "e8", "e9", "e10", "e11",
]


def safe_auc(y: np.ndarray, p: np.ndarray) -> float | None:
    if len(set(y.tolist())) < 2:
        return None
    return float(roc_auc_score(y, p))


def main() -> int:
    df = pd.read_csv(MERGED, encoding="utf-8-sig")
    for c in GBM_FEATS:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["truth"] = df["truth"].astype(int)

    import h2o
    from h2o import H2OFrame

    connected = False
    for port in range(54321, 54340):
        try:
            h2o.connect(url=f"http://127.0.0.1:{port}", verbose=False)
            connected = True
            print(f"[h2o] connected :{port}")
            break
        except Exception:
            pass
    if not connected:
        raise SystemExit("H2O not running")

    model = h2o.load_model(str(FNA / "models" / "GBM_grid_1_AutoML_1_20251209_00134_model_61"))
    feat = [n for n in model._model_json["output"]["names"] if n != "GROUP"]
    pred = model.predict(H2OFrame(df[feat])).as_data_frame()
    df["p1"] = pred["p1"].values if "p1" in pred.columns else pred.iloc[:, -1].values

    y = df["truth"].values
    p = df["p1"].values

    out: dict = {
        "pooled": {
            "n": int(len(df)),
            "auc": safe_auc(y, p),
            "mal": int((y == 1).sum()),
            "ben": int((y == 0).sum()),
        },
        "by_source": {},
        "by_center": {},
        "by_center_source": {},
        "score_stats": {},
    }

    for src, g in df.groupby("source"):
        out["by_source"][src] = {
            "n": int(len(g)),
            "auc": safe_auc(g["truth"].values, g["p1"].values),
            "mal": int((g["truth"] == 1).sum()),
            "ben": int((g["truth"] == 0).sum()),
            "p1_mean_mal": float(g.loc[g["truth"] == 1, "p1"].mean()) if (g["truth"] == 1).any() else None,
            "p1_mean_ben": float(g.loc[g["truth"] == 0, "p1"].mean()) if (g["truth"] == 0).any() else None,
        }

    for center, g in df.groupby("center"):
        yy = g["truth"].values
        pp = g["p1"].values
        out["by_center"][center] = {
            "n": int(len(g)),
            "auc": safe_auc(yy, pp),
            "mal": int((yy == 1).sum()),
            "ben": int((yy == 0).sum()),
            "p1_mean_mal": float(g.loc[g["truth"] == 1, "p1"].mean()) if (g["truth"] == 1).any() else None,
            "p1_mean_ben": float(g.loc[g["truth"] == 0, "p1"].mean()) if (g["truth"] == 0).any() else None,
            "src": g["source"].value_counts().to_dict(),
        }

    for (center, src), g in df.groupby(["center", "source"]):
        out["by_center_source"][f"{center}|{src}"] = {
            "n": int(len(g)),
            "auc": safe_auc(g["truth"].values, g["p1"].values),
            "mal": int((g["truth"] == 1).sum()),
            "ben": int((g["truth"] == 0).sum()),
        }

    # within-center AUC averaged (removes cross-center calibration offset)
    per_center_aucs = [v["auc"] for v in out["by_center"].values() if v["auc"] is not None]
    out["mean_within_center_auc"] = float(np.mean(per_center_aucs)) if per_center_aucs else None

    # pooled AUC after per-center z-score standardization of p1 (rank within center)
    df["p1_rankpct"] = df.groupby("center")["p1"].rank(pct=True)
    out["pooled_auc_center_rank"] = safe_auc(y, df["p1_rankpct"].values)

    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
