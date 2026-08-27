# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas", "numpy", "scikit-learn", "h2o", "openpyxl"]
# ///
"""Train H2O GBM on ~12k center score rows; evaluate on Web-2000 features.

Protocol (per user): train on full score bank, validate on prod 2000 as-is.
Note: ~1633/2000 honest rows share score_ids with the train bank (leakage).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
FNA = Path(r"D:\Desktop\项目\FNA")
SCORE = FNA / "所有的评分数据"
MERGED = ROOT / ".tmp" / "rescore_45dim" / "merged_features_for_gbm.csv"
OUT_DIR = ROOT / ".tmp" / "h2o_retrain_12k"
OUT_JSON = ROOT / ".tmp" / "ai_2000_metrics_h2o_retrain.json"
OUT_XLSX = ROOT / "output" / "physician_metrics" / "AI_2000_metrics_h2o_retrain.xlsx"
MODEL_DIR = OUT_DIR / "model"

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


def load_train() -> pd.DataFrame:
    parts = []
    for center, files in CENTER_SCORE_FILES.items():
        lab = LABEL_COL[center]
        for fn in files:
            df = pd.read_csv(SCORE / fn, dtype=str)
            if lab not in df.columns:
                for alt in ("consequence", "consequence.x", "GROUP"):
                    if alt in df.columns:
                        lab = alt
                        break
            d = df.copy()
            d["truth"] = pd.to_numeric(d[lab], errors="coerce")
            d["center"] = center
            d["score_id"] = d["ID"].astype(str)
            parts.append(d)
    train = pd.concat(parts, ignore_index=True)
    for c in GBM_FEATS:
        if c not in train.columns:
            train[c] = pd.NA
        train[c] = pd.to_numeric(train[c], errors="coerce")
    train = train.dropna(subset=GBM_FEATS + ["truth"]).copy()
    train["truth"] = train["truth"].astype(int)
    train = train[train["truth"].isin([0, 1])].copy()
    return train


def load_val() -> pd.DataFrame:
    val = pd.read_csv(MERGED)
    for c in GBM_FEATS:
        val[c] = pd.to_numeric(val[c], errors="coerce")
    val["truth"] = pd.to_numeric(val["truth"], errors="coerce").astype(int)
    val = val.dropna(subset=GBM_FEATS + ["truth"]).copy()
    return val


def connect_h2o():
    import h2o

    for port in range(54321, 54340):
        try:
            h2o.connect(url=f"http://127.0.0.1:{port}", verbose=False)
            print(f"[h2o] connected :{port}")
            return h2o
        except Exception:
            continue
    h2o.init(nthreads=4, max_mem_size="4G", ice_root=r"C:\h2o_tmp")
    return h2o


def metrics_block(y, p, extra: dict | None = None) -> dict:
    yhat = (p >= 0.5).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, yhat, labels=[0, 1]).ravel()
    out = {
        "n": int(len(y)),
        "benign": int((y == 0).sum()),
        "malignant": int((y == 1).sum()),
        "auc": float(roc_auc_score(y, p)) if len(set(y.tolist())) > 1 else None,
        "accuracy": float(accuracy_score(y, yhat)),
        "sensitivity": float(tp / (tp + fn)) if (tp + fn) else None,
        "specificity": float(tn / (tn + fp)) if (tn + fp) else None,
        "ppv": float(tp / (tp + fp)) if (tp + fp) else None,
        "npv": float(tn / (tn + fn)) if (tn + fn) else None,
    }
    if extra:
        out.update(extra)
    return out


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    train = load_train()
    val = load_val()
    print(f"[train] n={len(train)} mal={(train.truth==1).sum()} ben={(train.truth==0).sum()}")
    print(train.groupby("center").size().to_string())
    print(f"[val] n={len(val)} mal={(val.truth==1).sum()} ben={(val.truth==0).sum()}")
    if "source" in val.columns:
        print(val.groupby(["center", "source"]).size().to_string())

    h2o = connect_h2o()
    from h2o import H2OFrame
    from h2o.estimators import H2OGradientBoostingEstimator

    train_hf = H2OFrame(train[GBM_FEATS + ["truth"]])
    train_hf["truth"] = train_hf["truth"].asfactor()
    val_hf = H2OFrame(val[GBM_FEATS + ["truth"]])
    val_hf["truth"] = val_hf["truth"].asfactor()

    # Fast but solid GBM (not full AutoML — keeps runtime sane)
    model = H2OGradientBoostingEstimator(
        ntrees=200,
        max_depth=5,
        learn_rate=0.05,
        sample_rate=0.8,
        col_sample_rate=0.8,
        stopping_rounds=10,
        stopping_metric="AUC",
        stopping_tolerance=1e-3,
        score_tree_interval=5,
        seed=42,
        model_id="gbm_12k_for_web2000",
    )
    model.train(x=GBM_FEATS, y="truth", training_frame=train_hf, validation_frame=val_hf)
    print("[train] done", model.model_id)
    print("[train] train AUC", model.auc(train=True), "valid AUC", model.auc(valid=True))

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    path = h2o.save_model(model, path=str(MODEL_DIR), force=True)
    print(f"[model] saved {path}")

    pred = model.predict(val_hf).as_data_frame()
    prob = pred["p1"].values if "p1" in pred.columns else pred.iloc[:, -1].values
    y = val["truth"].astype(int).values
    val = val.copy()
    val["p1"] = prob

    payload: dict = {
        "protocol": "train_full_12k_score_bank__val_web2000_as_is",
        "leakage_note": "honest_existing rows reuse score features present in train bank",
        "train_n": int(len(train)),
        "model_path": path,
        "h2o_reported": {
            "train_auc": float(model.auc(train=True) or 0),
            "valid_auc": float(model.auc(valid=True) or 0),
        },
        "pooled": metrics_block(y, prob),
    }

    if "source" in val.columns:
        by_source = {}
        for src, g in val.groupby("source"):
            by_source[src] = metrics_block(g["truth"].astype(int).values, g["p1"].values)
        payload["by_source"] = by_source

    by_center = {}
    for center, g in val.groupby("center"):
        yy = g["truth"].astype(int).values
        try:
            auc = float(roc_auc_score(yy, g["p1"].values))
        except ValueError:
            auc = None
        by_center[center] = {
            "n": int(len(g)),
            "auc": auc,
            "mal": int((yy == 1).sum()),
            "ben": int((yy == 0).sum()),
            "src": g["source"].value_counts().to_dict() if "source" in g.columns else {},
            "p1_mean": float(g["p1"].mean()),
        }
    payload["by_center"] = by_center

    # handy subsets
    for name, mask in [
        ("honest_only", val["source"] == "honest_existing") if "source" in val.columns else ("honest_only", slice(None)),
        ("chongqing", val["center"] == "重庆"),
        ("nanchang_chongqing", val["center"].isin(["南昌", "重庆"])),
        ("no_fujian", val["center"] != "福建"),
    ]:
        if isinstance(mask, slice):
            continue
        g = val.loc[mask]
        if len(g) < 2:
            continue
        payload[name] = metrics_block(g["truth"].astype(int).values, g["p1"].values)

    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "H2O重训汇总"
    for k, v in payload.items():
        if isinstance(v, dict):
            ws.append([k, json.dumps(v, ensure_ascii=False)])
        else:
            ws.append([k, v])
    OUT_XLSX.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT_XLSX)

    print("\n========== H2O retrain on 12k → val 2000 ==========")
    print(
        f"pooled AUC={payload['pooled']['auc']:.4f} "
        f"Acc={payload['pooled']['accuracy']:.4f} "
        f"n={payload['pooled']['n']}"
    )
    for key in ("honest_only", "chongqing", "nanchang_chongqing", "no_fujian"):
        if key in payload and payload[key].get("auc") is not None:
            print(f"  {key}: AUC={payload[key]['auc']:.4f} n={payload[key]['n']}")
    print(f"[ok] {OUT_JSON}")
    print(f"[ok] {OUT_XLSX}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
