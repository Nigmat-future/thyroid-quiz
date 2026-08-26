# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas", "numpy", "scikit-learn", "h2o", "openpyxl"]
# ///
"""用生产 2000 题匹配 45 维评分，跑 GBM，输出 AI 指标 Excel/JSON。"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import unquote

os.environ.setdefault("TEMP", r"C:\h2o_tmp")
os.environ.setdefault("TMP", r"C:\h2o_tmp")

import numpy as np
import pandas as pd
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
ANSWERS_CANDIDATES = [
    ROOT / ".tmp" / "answers_dl.csv",
    ROOT / ".tmp" / "answers_export.csv",
]
FEEDBACK_QIDS = ROOT / ".tmp" / "feedback_question_ids.json"
OUT_JSON = ROOT / ".tmp" / "ai_2000_metrics.json"
OUT_XLSX = ROOT / "output" / "AI_2000_metrics.xlsx"
OUT_MATCHED = ROOT / ".tmp" / "ai_2000_matched_scores.csv"

FNA = Path(r"D:\Desktop\项目\FNA")
SCORE = FNA / "所有的评分数据"
MODEL_SRC = FNA / "models" / "GBM_grid_1_AutoML_1_20251209_00134_model_61"
MODEL_PATH = Path(r"C:\h2o_tmp\gbm_model_61")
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
IMAGE_CSV_BY_CENTER = {
    "福建": FNA / "全部图片 csv" / "福建.csv",
    "九江": FNA / "九江" / "九江.csv",
    "重庆": FNA / "全部图片 csv" / "重庆.csv",
    "苏州": FNA / "全部图片 csv" / "苏州.csv",
}


def find_answers() -> Path:
    for path in ANSWERS_CANDIDATES:
        if path.exists() and path.stat().st_size > 1000:
            return path
    raise SystemExit("缺少 answers_dl.csv / answers_export.csv，先拉取生产 answers.csv")


def load_prod_2000(answers_path: Path) -> pd.DataFrame:
    """Dedup production questions by question_id."""
    by_qid: dict[str, dict] = {}
    with answers_path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            qid = (row.get("question_id") or "").strip()
            if not qid:
                continue
            center = (row.get("source_center") or "").strip()
            file_path = (row.get("source_file_path") or "").strip()
            tb = row.get("truth_binary")
            if not center or not file_path or tb not in ("0", "1"):
                continue
            by_qid[qid] = {
                "question_id": int(qid),
                "center": center,
                "file_path": file_path,
                "truth": int(tb),
            }
    df = pd.DataFrame(sorted(by_qid.values(), key=lambda x: x["question_id"]))
    print(f"[prod] unique questions={len(df)} from {answers_path.name}")
    return df


def build_filename_score_maps() -> dict[str, dict[str, str]]:
    maps: dict[str, dict[str, str]] = {}
    for center, image_csv in IMAGE_CSV_BY_CENTER.items():
        if not image_csv.exists():
            print(f"[warn] missing image csv for {center}: {image_csv}")
            continue
        score_files = CENTER_SCORE_FILES[center]
        image_df = pd.read_csv(image_csv, dtype=str)
        score_df = pd.concat(
            [pd.read_csv(SCORE / filename, dtype=str) for filename in score_files],
            ignore_index=True,
        )
        filename_map: dict[str, str] = {}
        for index in range(min(len(image_df), len(score_df))):
            object_path = unquote(str(image_df.iloc[index]["object"]))
            filename = Path(object_path).name.lower()
            filename_map[filename] = str(score_df.iloc[index]["ID"])
        maps[center] = filename_map
    return maps


def load_score_tables() -> dict[str, pd.DataFrame]:
    tables: dict[str, pd.DataFrame] = {}
    for center, files in CENTER_SCORE_FILES.items():
        dfs: list[pd.DataFrame] = []
        for filename in files:
            path = SCORE / filename
            if not path.exists():
                raise SystemExit(f"缺少评分文件: {path}")
            df = pd.read_csv(path, dtype=str)
            label_col = LABEL_COL[center]
            if label_col not in df.columns:
                for alias in ("consequence", "consequence.x", "GROUP"):
                    if alias in df.columns:
                        label_col = alias
                        break
            df["_label_col"] = label_col
            dfs.append(df)
        tables[center] = pd.concat(dfs, ignore_index=True)
    return tables


def _pick(ids: set[str], candidates: list[str]) -> str | None:
    for candidate in candidates:
        if candidate in ids:
            return candidate
    return None


def path_to_score_id(
    center: str,
    file_path: str,
    ids_set: set[str],
    filename_maps: dict[str, dict[str, str]],
) -> str | None:
    name = Path(file_path).name.lower()
    stem = Path(file_path).stem

    filename_map = filename_maps.get(center)
    if filename_map and name in filename_map:
        score_id = filename_map[name]
        if score_id in ids_set:
            return score_id

    if center == "赣医":
        match = re.search(r"(c\d{7})", name, re.I)
        if match:
            num = match.group(1)[1:]
            return _pick(
                ids_set,
                [f"ganyinew_{num}", f"ganyinew{num}", f"ganyiold_{num}", f"ganyiold{num}"],
            )

    if center == "赣人民":
        match = re.search(r"(c\d{6,7})", name, re.I)
        if match:
            num = match.group(1)[1:]
            return _pick(
                ids_set,
                [
                    f"ganrenminnew{num}_",
                    f"ganrenminold{num}_",
                    f"ganrenminnew_{num}_",
                    f"ganrenminold_{num}_",
                ],
            )

    if center == "福建":
        match = re.search(r"c(\d{5,8})", name, re.I)
        if match:
            num = match.group(1)
            hits = [item for item in ids_set if num in item]
            if len(hits) == 1:
                return hits[0]
            if hits:
                return sorted(hits, key=len)[0]

    if center == "重庆":
        nums = re.findall(r"(\d{3,4})", stem)
        for num in nums:
            hits = [item for item in ids_set if num in item]
            if len(hits) == 1:
                return hits[0]
        if nums:
            for num in nums:
                candidates = [
                    f"chongqing{num}",
                    f"chongqing_{num}",
                    f"chongqing00_{num}",
                    f"chongqing000{num[-2:]}_00",
                ]
                found = _pick(ids_set, candidates)
                if found:
                    return found

    if center == "苏州":
        match = re.search(r"(c\d{7})", name, re.I)
        if match:
            num = match.group(1)[1:]
            return _pick(ids_set, [f"sz{num}"])
        for num in re.findall(r"(\d{7})", name):
            found = _pick(ids_set, [f"sz{num}"])
            if found:
                return found

    if center == "九江":
        # Filename C15-0331 / RPC23-0180... → score ID 150331 / 230180
        m = re.search(r"(?:rpc|c)(\d{2})-(\d{4})", name, re.I)
        if m:
            cand = m.group(1) + m.group(2)
            if cand in ids_set:
                return cand
        for num in re.findall(r"(\d{5,6})", name):
            if num in ids_set:
                return num

    if center == "南昌":
        for num in re.findall(r"(\d{5,6})", name):
            found = _pick(ids_set, [f"nanchang{num}"])
            if found:
                return found
        lead = re.match(r"^(\d+)", stem)
        if lead:
            return _pick(ids_set, [f"nanchang{lead.group(1)}"])

    return None


def match_web_to_scores(
    web: pd.DataFrame,
    tables: dict[str, pd.DataFrame],
    filename_maps: dict[str, dict[str, str]],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    matched: list[dict] = []
    unmatched: list[dict] = []
    for _, row in web.iterrows():
        center = str(row["center"])
        if center not in tables:
            unmatched.append(row.to_dict())
            continue
        score_df = tables[center]
        ids_set = set(score_df["ID"].astype(str))
        score_id = path_to_score_id(center, str(row["file_path"]), ids_set, filename_maps)
        if score_id is None:
            unmatched.append(row.to_dict())
            continue
        score_row = score_df[score_df["ID"] == score_id].iloc[0]
        item = {
            "question_id": int(row["question_id"]),
            "center": center,
            "file_path": row["file_path"],
            "truth": int(row["truth"]),
            "score_id": score_id,
        }
        for feat in FEATS:
            item[feat] = score_row.get(feat)
        matched.append(item)
    return pd.DataFrame(matched), pd.DataFrame(unmatched)


def run_gbm_auc(matched: pd.DataFrame) -> dict:
    import h2o
    from h2o import H2OFrame
    from sklearn.metrics import accuracy_score, confusion_matrix, roc_auc_score

    if not MODEL_PATH.exists():
        if not MODEL_SRC.exists():
            raise SystemExit(f"缺少 GBM 模型: {MODEL_SRC}")
        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(MODEL_SRC, MODEL_PATH)

    load_path = str(MODEL_SRC if MODEL_SRC.exists() else MODEL_PATH)

    connected = False
    for port in (54321, 54325, 54327, 54329):
        try:
            h2o.connect(url=f"http://127.0.0.1:{port}", verbose=False)
            connected = True
            print(f"[h2o] connected existing server :{port}")
            break
        except Exception:
            continue
    if not connected:
        try:
            h2o.init(nthreads=2, max_mem_size="2G", ice_root="C:/h2o_tmp")
        except UnicodeDecodeError:
            for port in range(54321, 54340):
                try:
                    h2o.connect(url=f"http://127.0.0.1:{port}", verbose=False)
                    connected = True
                    print(f"[h2o] recovered connect :{port}")
                    break
                except Exception:
                    continue
            if not connected:
                raise
    try:
        model = h2o.load_model(load_path)
        feat = [name for name in model._model_json["output"]["names"] if name != "GROUP"]
        x = matched.copy()
        for column in feat:
            if column in x.columns:
                x[column] = pd.to_numeric(x[column], errors="coerce")
        hf = H2OFrame(x[[column for column in feat if column in x.columns]])
        pred = model.predict(hf).as_data_frame()
        prob = pred["p1"].values if "p1" in pred.columns else pred.iloc[:, -1].values

        y_true = matched["truth"].astype(int).values
        y_pred = (prob >= 0.5).astype(int)
        auc = float(roc_auc_score(y_true, prob))
        acc = float(accuracy_score(y_true, y_pred))
        tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()

        by_center = []
        for center, group in matched.assign(prob=prob).groupby("center"):
            yt = group["truth"].astype(int).values
            yp = group["prob"].values
            try:
                center_auc = float(roc_auc_score(yt, yp))
            except ValueError:
                center_auc = float("nan")
            by_center.append(
                {
                    "center": center,
                    "n": int(len(group)),
                    "benign": int((yt == 0).sum()),
                    "malignant": int((yt == 1).sum()),
                    "auc": center_auc,
                }
            )

        return {
            "n": int(len(y_true)),
            "benign": int((y_true == 0).sum()),
            "malignant": int((y_true == 1).sum()),
            "auc": auc,
            "accuracy": acc,
            "sensitivity": float(tp / (tp + fn)) if (tp + fn) else None,
            "specificity": float(tn / (tn + fp)) if (tn + fp) else None,
            "ppv": float(tp / (tp + fp)) if (tp + fp) else None,
            "npv": float(tn / (tn + fn)) if (tn + fn) else None,
            "tp": int(tp),
            "fp": int(fp),
            "tn": int(tn),
            "fn": int(fn),
            "by_center": by_center,
            "probs": [float(p) for p in prob],
        }
    finally:
        try:
            h2o.cluster().shutdown(prompt=False)
        except Exception:
            pass


def write_xlsx(path: Path, results: dict, meta: dict) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "AI汇总"
    ws.append(["指标", "值"])
    for key in (
        "prod_questions",
        "matched",
        "unmatched",
        "match_rate",
        "flagged_excluded",
        "n",
        "benign",
        "malignant",
        "auc",
        "accuracy",
        "sensitivity",
        "specificity",
        "ppv",
        "npv",
        "tp",
        "fp",
        "tn",
        "fn",
    ):
        if key in meta or key in results:
            ws.append([key, meta.get(key, results.get(key))])

    ws2 = wb.create_sheet("分中心")
    ws2.append(["中心", "n", "benign", "malignant", "auc"])
    for row in results.get("by_center") or []:
        ws2.append([row["center"], row["n"], row["benign"], row["malignant"], row["auc"]])

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def main() -> int:
    answers = find_answers()
    web = load_prod_2000(answers)
    tables = load_score_tables()
    filename_maps = build_filename_score_maps()
    matched, unmatched = match_web_to_scores(web, tables, filename_maps)
    print(f"[match] matched={len(matched)} unmatched={len(unmatched)}")
    if not unmatched.empty:
        print("[unmatched by center]")
        print(unmatched["center"].value_counts().to_string())

    flagged: set[int] = set()
    if FEEDBACK_QIDS.exists():
        flagged = {int(x) for x in json.loads(FEEDBACK_QIDS.read_text(encoding="utf-8"))}

    matched_no_fb = matched
    if flagged and not matched.empty:
        matched_no_fb = matched[~matched["question_id"].isin(flagged)].copy()

    if matched.empty:
        raise SystemExit("没有匹配到任何评分行，无法计算 AI AUC")

    matched.to_csv(OUT_MATCHED, index=False, encoding="utf-8-sig")
    results = run_gbm_auc(matched)
    results_no_fb = run_gbm_auc(matched_no_fb) if len(matched_no_fb) else None

    meta = {
        "prod_questions": int(len(web)),
        "matched": int(len(matched)),
        "unmatched": int(len(unmatched)),
        "match_rate": float(len(matched) / len(web)) if len(web) else 0.0,
        "flagged_excluded": int(len(flagged)),
        "model": str(MODEL_SRC),
        "score_dir": str(SCORE),
    }
    payload = {**meta, **{k: v for k, v in results.items() if k != "probs"}}
    if results_no_fb:
        payload["no_feedback"] = {k: v for k, v in results_no_fb.items() if k != "probs"}

    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_xlsx(OUT_XLSX, results, meta)

    print("\n========== AI GBM on prod 2000 ==========")
    print(
        f"match_rate={meta['match_rate']:.3f} n={results['n']} "
        f"AUC={results['auc']:.4f} Acc={results['accuracy']:.4f}"
    )
    print(
        f"Sens={results['sensitivity']:.4f} Spec={results['specificity']:.4f} "
        f"PPV={results['ppv']:.4f} NPV={results['npv']:.4f}"
    )
    if results_no_fb:
        print(
            f"[no_feedback] n={results_no_fb['n']} AUC={results_no_fb['auc']:.4f} "
            f"Acc={results_no_fb['accuracy']:.4f}"
        )
    print(f"[ok] {OUT_JSON}")
    print(f"[ok] {OUT_XLSX}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
