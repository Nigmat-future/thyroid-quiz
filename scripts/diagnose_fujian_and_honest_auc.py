"""Diagnose Fujian image↔score ID correspondence and recompute pooled AI AUC on honest matches."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import unquote

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FNA = Path(r"D:\Desktop\项目\FNA")
SCORE = FNA / "所有的评分数据"
MODEL_SRC = FNA / "models" / "GBM_grid_1_AutoML_1_20251209_00134_model_61"
ANSWERS = ROOT / ".tmp" / "answers_dl.csv"
OUT_JSON = ROOT / ".tmp" / "ai_2000_metrics_honest.json"
OUT_XLSX = ROOT / "output" / "physician_metrics" / "AI_2000_metrics_honest.xlsx"
FEATS = [f"a{i}" for i in range(1, 17)] + [f"b{i}" for i in range(1, 17)] + [f"e{i}" for i in range(1, 14)]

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


def load_prod() -> pd.DataFrame:
    ans = pd.read_csv(ANSWERS, dtype=str)
    q = ans.drop_duplicates("question_id")
    rows = []
    for _, r in q.iterrows():
        if r.get("truth_binary") not in ("0", "1"):
            continue
        if not r.get("source_center") or not r.get("source_file_path"):
            continue
        rows.append(
            {
                "question_id": int(r["question_id"]),
                "center": r["source_center"],
                "file_path": r["source_file_path"],
                "truth": int(r["truth_binary"]),
            }
        )
    return pd.DataFrame(rows)


def load_tables() -> dict[str, pd.DataFrame]:
    out = {}
    for center, files in CENTER_SCORE_FILES.items():
        df = pd.concat([pd.read_csv(SCORE / f, dtype=str) for f in files], ignore_index=True)
        lab = LABEL_COL[center]
        if lab not in df.columns:
            for a in ("consequence", "consequence.x", "GROUP"):
                if a in df.columns:
                    lab = a
                    break
        df["_label"] = pd.to_numeric(df[lab], errors="coerce")
        out[center] = df
    return out


def pick(ids: set[str], cands: list[str]) -> str | None:
    for c in cands:
        if c in ids:
            return c
    return None


def honest_score_id(center: str, file_path: str, ids: set[str]) -> str | None:
    """Only deterministic ID rules — never row-align image CSV to score CSV."""
    name = Path(file_path).name.lower()
    stem = Path(file_path).stem

    if center == "赣医":
        m = re.search(r"(c\d{7})", name, re.I)
        if m:
            num = m.group(1)[1:]
            return pick(ids, [f"ganyinew_{num}", f"ganyinew{num}", f"ganyiold_{num}", f"ganyiold{num}"])

    if center == "赣人民":
        m = re.search(r"(c\d{6,7})", name, re.I)
        if m:
            num = m.group(1)[1:]
            return pick(
                ids,
                [
                    f"ganrenminnew{num}_",
                    f"ganrenminold{num}_",
                    f"ganrenminnew_{num}_",
                    f"ganrenminold_{num}_",
                ],
            )

    if center == "福建":
        # 1) 外部对照表（.tmp/fujian_image_score_map.csv）优先
        try:
            from scripts.fujian_map import load_fujian_filename_map

            fmap = load_fujian_filename_map()
            hit = fmap.get(name) or fmap.get(Path(file_path).name.lower())
            if hit and hit in ids:
                return hit
        except Exception:
            pass
        # 2) 弱公式：c190745 → fujian19190745（本地仅极少命中，不作主路径）
        m = re.search(r"c(\d{6,8})", name, re.I)
        if not m:
            return None
        cnum = m.group(1)
        cands = [f"fujian{cnum}", f"fujian{cnum[:2]}{cnum}"]
        for yy in ("19", "20", "21", "22", "23", "24", "25"):
            cands.append(f"fujian{yy}{cnum}")
        for cand in cands:
            if cand in ids:
                return cand
        return None

    if center == "重庆":
        nums = re.findall(r"(\d{3,4})", stem)
        for num in nums:
            hits = [i for i in ids if num in i]
            if len(hits) == 1:
                return hits[0]
        for num in nums:
            found = pick(
                ids,
                [
                    f"chongqing{num}",
                    f"chongqing_{num}",
                    f"chongqing00_{num}",
                    f"chongqing000{num[-2:]}_00",
                ],
            )
            if found:
                return found
        return None

    if center == "苏州":
        m = re.search(r"(c\d{7})", name, re.I)
        if m:
            return pick(ids, [f"sz{m.group(1)[1:]}"])
        for num in re.findall(r"(\d{7})", name):
            found = pick(ids, [f"sz{num}"])
            if found:
                return found
        return None

    if center == "九江":
        # Filename C15-0331 / RPC23-0180... → score ID 150331 / 230180
        m = re.search(r"(?:rpc|c)(\d{2})-(\d{4})", name, re.I)
        if m:
            cand = m.group(1) + m.group(2)
            if cand in ids:
                return cand
        for num in re.findall(r"(\d{5,6})", name):
            if num in ids:
                return num
        return None

    if center == "南昌":
        for num in re.findall(r"(\d{5,6})", name):
            found = pick(ids, [f"nanchang{num}"])
            if found:
                return found
        lead = re.match(r"^(\d+)", stem)
        if lead:
            return pick(ids, [f"nanchang{lead.group(1)}"])
        return None

    return None


def diagnose_fujian(tables: dict[str, pd.DataFrame], web: pd.DataFrame) -> dict:
    sc = tables["福建"]
    ids = set(sc["ID"].astype(str))
    img = pd.read_csv(FNA / "全部图片 csv" / "福建.csv", dtype=str)
    test = pd.read_csv(FNA / "福建test.csv", dtype=str)
    fj_web = web[web["center"] == "福建"]

    # case digits from filenames present in score IDs?
    needles_hit = 0
    for _, r in fj_web.iterrows():
        m = re.search(r"c(\d{5,8})", Path(r["file_path"]).name, re.I)
        if m and any(m.group(1) in i for i in ids):
            needles_hit += 1

    formula_hit = 0
    for _, r in fj_web.iterrows():
        if honest_score_id("福建", r["file_path"], ids):
            formula_hit += 1

    return {
        "score_rows": len(sc),
        "image_csv_rows": len(img),
        "test_rows": len(test),
        "web_rows": len(fj_web),
        "score_id_examples": sc["ID"].head(5).tolist(),
        "image_name_examples": [
            Path(unquote(str(x))).name for x in img["object"].head(5)
        ],
        "web_name_examples": [Path(p).name for p in fj_web["file_path"].head(5)],
        "case_digits_found_in_any_score_id": needles_hit,
        "formula_fujianYYcnum_hits": formula_hit,
        "row_align_valid": len(img) == len(sc),
        "conclusion": (
            "福建图片文件名病例号(c203831)与评分表ID(fujian20200006)不是同一套编号；"
            "图片665 vs 评分2480，不能按行对齐；现有文件无法可靠一一对应。"
        ),
    }


def match_all(web: pd.DataFrame, tables: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    matched, unmatched = [], []
    for _, row in web.iterrows():
        center = row["center"]
        df = tables[center]
        ids = set(df["ID"].astype(str))
        sid = honest_score_id(center, row["file_path"], ids)
        if sid is None:
            unmatched.append(row.to_dict())
            continue
        srow = df[df["ID"] == sid].iloc[0]
        score_label = srow["_label"]
        # keep only if score label agrees with web truth (guards against wrong ID)
        if pd.notna(score_label) and int(score_label) != int(row["truth"]):
            unmatched.append({**row.to_dict(), "reason": "label_mismatch", "score_id": sid})
            continue
        item = {
            "question_id": row["question_id"],
            "center": center,
            "file_path": row["file_path"],
            "truth": int(row["truth"]),
            "score_id": sid,
        }
        for f in FEATS:
            item[f] = srow.get(f)
        matched.append(item)
    return pd.DataFrame(matched), pd.DataFrame(unmatched)


def run_auc(matched: pd.DataFrame) -> dict:
    import h2o
    from h2o import H2OFrame
    from sklearn.metrics import accuracy_score, confusion_matrix, roc_auc_score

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
        raise SystemExit("H2O not running; start cluster first")

    model = h2o.load_model(str(MODEL_SRC))
    feat = [n for n in model._model_json["output"]["names"] if n != "GROUP"]
    x = matched.copy()
    for c in feat:
        if c in x.columns:
            x[c] = pd.to_numeric(x[c], errors="coerce")
    hf = H2OFrame(x[[c for c in feat if c in x.columns]])
    pred = model.predict(hf).as_data_frame()
    prob = pred["p1"].values if "p1" in pred.columns else pred.iloc[:, -1].values
    y = matched["truth"].astype(int).values
    yhat = (prob >= 0.5).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, yhat, labels=[0, 1]).ravel()
    return {
        "n": int(len(y)),
        "benign": int((y == 0).sum()),
        "malignant": int((y == 1).sum()),
        "auc": float(roc_auc_score(y, prob)),
        "accuracy": float(accuracy_score(y, yhat)),
        "sensitivity": float(tp / (tp + fn)) if (tp + fn) else None,
        "specificity": float(tn / (tn + fp)) if (tn + fp) else None,
        "ppv": float(tp / (tp + fp)) if (tp + fp) else None,
        "npv": float(tn / (tn + fn)) if (tn + fn) else None,
    }


def main() -> int:
    web = load_prod()
    tables = load_tables()
    fj = diagnose_fujian(tables, web)
    print("=== 福建对应诊断 ===")
    print(json.dumps(fj, ensure_ascii=False, indent=2))

    matched, unmatched = match_all(web, tables)
    print(
        f"\n[honest match] prod={len(web)} matched={len(matched)} unmatched={len(unmatched)} "
        f"rate={len(matched)/len(web):.3f}"
    )
    if not unmatched.empty and "center" in unmatched.columns:
        print(unmatched["center"].value_counts().to_string())

    if matched.empty or matched["truth"].nunique() < 2:
        raise SystemExit("honest matched set empty or single-class; cannot AUC")

    # pooled only — no by-center requirement
    metrics = run_auc(matched)
    payload = {
        "mode": "honest_id_match_pooled",
        "prod_questions": int(len(web)),
        "matched": int(len(matched)),
        "unmatched": int(len(unmatched)),
        "match_rate": float(len(matched) / len(web)),
        "fujian_diagnosis": fj,
        "matched_by_center": matched["center"].value_counts().to_dict(),
        **metrics,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "AI汇总_诚实匹配"
    for k, v in payload.items():
        if k in ("fujian_diagnosis", "matched_by_center"):
            ws.append([k, json.dumps(v, ensure_ascii=False)])
        else:
            ws.append([k, v])
    OUT_XLSX.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT_XLSX)

    print("\n========== POOLED AI AUC (honest matches only) ==========")
    print(
        f"n={metrics['n']} AUC={metrics['auc']:.4f} Acc={metrics['accuracy']:.4f} "
        f"Sens={metrics['sensitivity']:.4f} Spec={metrics['specificity']:.4f}"
    )
    print(f"[ok] {OUT_JSON}")
    print(f"[ok] {OUT_XLSX}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
