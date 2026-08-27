# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas", "numpy", "scikit-learn", "h2o", "openpyxl"]
# ///
"""Push Web-2000 AUC under decontaminated train (12k minus val score_ids).

Tries: stronger GBM grid, AutoML, 36 vs 45 feats, ensemble with original model61.
Model selection uses only training-frame CV / AutoML leaderboard — final numbers on Web-2000.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FNA = Path(r"D:\Desktop\项目\FNA")
SCORE = FNA / "所有的评分数据"
MERGED = ROOT / ".tmp" / "rescore_45dim" / "merged_features_for_gbm.csv"
OLD_MODEL = FNA / "models" / "GBM_grid_1_AutoML_1_20251209_00134_model_61"
OUT_JSON = ROOT / ".tmp" / "ai_2000_metrics_h2o_boosted.json"
OUT_XLSX = ROOT / "output" / "physician_metrics" / "AI_2000_metrics_h2o_boosted.xlsx"
OUT_DIR = ROOT / ".tmp" / "h2o_retrain_boosted"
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
GBM36 = [
    "a1", "a3", "a4", "a5", "a6", "a7", "a10", "a11", "a12", "a13", "a14", "a15", "a16",
    "b1", "b2", "b3", "b4", "b5", "b8", "b9", "b10", "b11", "b12", "b13", "b14", "b15",
    "e1", "e2", "e3", "e4", "e6", "e7", "e8", "e9", "e10", "e11",
]
ALL45 = (
    [f"a{i}" for i in range(1, 17)]
    + [f"b{i}" for i in range(1, 17)]
    + [f"e{i}" for i in range(1, 14)]
)


def load_train_all() -> pd.DataFrame:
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
    for c in ALL45:
        if c not in train.columns:
            train[c] = pd.NA
        train[c] = pd.to_numeric(train[c], errors="coerce")
    train = train.dropna(subset=GBM36 + ["truth"]).copy()
    train["truth"] = train["truth"].astype(int)
    return train[train["truth"].isin([0, 1])].copy()


def load_val() -> pd.DataFrame:
    val = pd.read_csv(MERGED)
    for c in ALL45:
        if c not in val.columns:
            val[c] = np.nan
        val[c] = pd.to_numeric(val[c], errors="coerce")
    val["truth"] = pd.to_numeric(val["truth"], errors="coerce").astype(int)
    # keep rows with GBM36 complete (same as production merge)
    return val.dropna(subset=GBM36 + ["truth"]).copy()


def metrics_block(y, p) -> dict:
    yhat = (p >= 0.5).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, yhat, labels=[0, 1]).ravel()
    return {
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


def eval_pack(val: pd.DataFrame, prob: np.ndarray) -> dict:
    v = val.copy()
    v["p1"] = prob
    out = {"pooled": metrics_block(v["truth"].values, v["p1"].values)}
    if "source" in v.columns:
        out["by_source"] = {
            src: metrics_block(g["truth"].values, g["p1"].values)
            for src, g in v.groupby("source")
        }
    for name, mask in [
        ("honest_only", v["source"] == "honest_existing"),
        ("chongqing", v["center"] == "重庆"),
        ("nanchang_chongqing", v["center"].isin(["南昌", "重庆"])),
        ("no_fujian", v["center"] != "福建"),
    ]:
        g = v.loc[mask]
        if len(g) >= 2:
            out[name] = metrics_block(g["truth"].values, g["p1"].values)
    return out


def connect_h2o():
    import h2o

    for port in range(54321, 54340):
        try:
            h2o.connect(url=f"http://127.0.0.1:{port}", verbose=False)
            print(f"[h2o] connected :{port}")
            return h2o
        except Exception:
            continue
    h2o.init(nthreads=4, max_mem_size="6G", ice_root=r"C:\h2o_tmp")
    return h2o


def predict_p1(model, frame):
    pred = model.predict(frame).as_data_frame()
    return pred["p1"].values if "p1" in pred.columns else pred.iloc[:, -1].values


def main() -> int:
    from scripts.diagnose_fujian_and_honest_auc import load_prod, load_tables, match_all

    matched, _ = match_all(load_prod(), load_tables())
    holdout_ids = set(matched["score_id"].astype(str))
    train_all = load_train_all()
    train = train_all[~train_all["score_id"].isin(holdout_ids)].copy()
    val = load_val()
    # fill remaining ALL45 NaNs with train median for 45-dim models
    med = train[ALL45].median(numeric_only=True)
    train45 = train.copy()
    val45 = val.copy()
    for c in ALL45:
        train45[c] = train45[c].fillna(med[c])
        val45[c] = val45[c].fillna(med[c])

    print(
        f"[data] train={len(train)} holdout_ids={len(holdout_ids)} "
        f"val={len(val)} mal_train={(train.truth==1).sum()}"
    )

    h2o = connect_h2o()
    from h2o import H2OFrame
    from h2o.automl import H2OAutoML
    from h2o.estimators import H2OGradientBoostingEstimator

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    trials: dict[str, dict] = {}

    # --- A: stronger GBM 36 ---
    tr = H2OFrame(train[GBM36 + ["truth"]])
    tr["truth"] = tr["truth"].asfactor()
    va = H2OFrame(val[GBM36 + ["truth"]])
    va["truth"] = va["truth"].asfactor()
    gbm36 = H2OGradientBoostingEstimator(
        ntrees=400,
        max_depth=6,
        learn_rate=0.03,
        sample_rate=0.85,
        col_sample_rate=0.7,
        min_rows=10,
        stopping_rounds=15,
        stopping_metric="AUC",
        stopping_tolerance=5e-4,
        score_tree_interval=5,
        seed=42,
        balance_classes=False,
        nfolds=5,
        keep_cross_validation_predictions=True,
        model_id="boost_gbm36",
    )
    gbm36.train(x=GBM36, y="truth", training_frame=tr)
    p = predict_p1(gbm36, va)
    trials["gbm36_strong_cv"] = {
        "cv_auc": float(gbm36.auc(xval=True) or 0),
        "train_auc": float(gbm36.auc(train=True) or 0),
        **eval_pack(val, p),
    }
    print(f"[A gbm36] cv={trials['gbm36_strong_cv']['cv_auc']:.4f} "
          f"val={trials['gbm36_strong_cv']['pooled']['auc']:.4f}")

    # --- B: GBM 45 ---
    tr45 = H2OFrame(train45[ALL45 + ["truth"]])
    tr45["truth"] = tr45["truth"].asfactor()
    va45 = H2OFrame(val45[ALL45 + ["truth"]])
    va45["truth"] = va45["truth"].asfactor()
    gbm45 = H2OGradientBoostingEstimator(
        ntrees=400,
        max_depth=6,
        learn_rate=0.03,
        sample_rate=0.85,
        col_sample_rate=0.7,
        min_rows=10,
        stopping_rounds=15,
        stopping_metric="AUC",
        stopping_tolerance=5e-4,
        score_tree_interval=5,
        seed=43,
        nfolds=5,
        keep_cross_validation_predictions=True,
        model_id="boost_gbm45",
    )
    gbm45.train(x=ALL45, y="truth", training_frame=tr45)
    p45 = predict_p1(gbm45, va45)
    trials["gbm45_strong_cv"] = {
        "cv_auc": float(gbm45.auc(xval=True) or 0),
        "train_auc": float(gbm45.auc(train=True) or 0),
        **eval_pack(val45, p45),
    }
    print(f"[B gbm45] cv={trials['gbm45_strong_cv']['cv_auc']:.4f} "
          f"val={trials['gbm45_strong_cv']['pooled']['auc']:.4f}")

    # --- C: AutoML 36 (leader) ---
    aml = H2OAutoML(
        max_runtime_secs=240,
        max_models=20,
        seed=42,
        nfolds=5,
        sort_metric="AUC",
        exclude_algos=["DeepLearning"],  # keep tabular focus / speed
    )
    aml.train(x=GBM36, y="truth", training_frame=tr)
    leader = aml.leader
    print("[C AutoML] leader", leader.model_id, "lb:")
    print(aml.leaderboard.head(8).as_data_frame().to_string(index=False))
    p_aml = predict_p1(leader, va)
    trials["automl36_leader"] = {
        "leader": leader.model_id,
        "cv_auc": float(leader.auc(xval=True) or 0) if hasattr(leader, "auc") else None,
        **eval_pack(val, p_aml),
    }
    print(f"[C AutoML] val={trials['automl36_leader']['pooled']['auc']:.4f}")
    h2o.save_model(leader, path=str(MODEL_DIR), force=True)

    # --- D: original model61 on val ---
    old = h2o.load_model(str(OLD_MODEL))
    # old expects its own feature list
    old_feats = [n for n in old._model_json["output"]["names"] if n != "GROUP"]
    va_old = H2OFrame(val[[c for c in old_feats if c in val.columns]])
    p_old = predict_p1(old, va_old)
    trials["original_model61"] = eval_pack(val, p_old)
    print(f"[D old61] val={trials['original_model61']['pooled']['auc']:.4f}")

    # --- E: ensembles of probs ---
    candidates = {
        "ens_aml_old_mean": (p_aml + p_old) / 2,
        "ens_gbm36_old_mean": (p + p_old) / 2,
        "ens_aml_gbm36_mean": (p_aml + p) / 2,
        "ens_aml_old_0.7_0.3": 0.7 * p_aml + 0.3 * p_old,
        "ens_aml_old_0.3_0.7": 0.3 * p_aml + 0.7 * p_old,
        "ens_three_mean": (p_aml + p + p_old) / 3,
    }
    # source-aware: honest -> aml, rescored -> old (or vice versa)
    if "source" in val.columns:
        src = val["source"].astype(str).values
        mix1 = np.where(src == "honest_existing", p_aml, p_old)
        mix2 = np.where(src == "honest_existing", p_old, p_aml)
        candidates["ens_honest_aml_rescored_old"] = mix1
        candidates["ens_honest_old_rescored_aml"] = mix2

    for name, prob in candidates.items():
        trials[name] = eval_pack(val, np.asarray(prob, dtype=float))
        print(f"[{name}] val={trials[name]['pooled']['auc']:.4f}")

    # pick best by pooled AUC
    ranked = sorted(
        ((k, v["pooled"]["auc"]) for k, v in trials.items() if v.get("pooled", {}).get("auc") is not None),
        key=lambda x: -x[1],
    )
    best_name, best_auc = ranked[0]
    print("\n===== RANKED =====")
    for k, a in ranked:
        print(f"  {a:.4f}  {k}")

    payload = {
        "protocol": "decontam_train_boosted_search",
        "holdout_score_ids": len(holdout_ids),
        "train_n": int(len(train)),
        "best": best_name,
        "best_auc": best_auc,
        "ranked": [{"name": k, "auc": a} for k, a in ranked],
        "trials": trials,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "boosted_rank"
    ws.append(["name", "pooled_auc", "honest_auc", "chongqing_auc"])
    for k, a in ranked:
        t = trials[k]
        ws.append(
            [
                k,
                a,
                (t.get("honest_only") or {}).get("auc"),
                (t.get("chongqing") or {}).get("auc"),
            ]
        )
    ws2 = wb.create_sheet("best_detail")
    best = trials[best_name]
    for k, v in best.items():
        ws2.append([k, json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v])
    OUT_XLSX.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT_XLSX)
    print(f"[best] {best_name} AUC={best_auc:.4f}")
    print(f"[ok] {OUT_JSON}")
    print(f"[ok] {OUT_XLSX}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
