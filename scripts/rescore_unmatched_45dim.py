# /// script
# requires-python = ">=3.11"
# dependencies = ["openai", "pyyaml", "pandas", "openpyxl", "httpx"]
# ///
"""对诚实匹配失败的 Web 2000 图片，用 gpt-4o / gpt-4.1 / gemini-2.5-pro 并发重评 45 维，再跑 GBM。"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FNA = Path(r"D:\Desktop\项目\FNA")
AGENT = Path(r"D:\Desktop\项目\Agent")
UNMATCHED_CSV = ROOT / ".tmp" / "unmatched_for_rescore.csv"
# 重庆诚实匹配 + 已 API 重评之外：南昌/赣人民/赣医/苏州诚实匹配图
HONEST_NON_CQ_CSV = ROOT / ".tmp" / "honest_non_cq_for_rescore.csv"
CONFIG = ROOT / ".tmp" / "rescore_api_config.yaml"
OUT_DIR = ROOT / ".tmp" / "rescore_45dim"
CHECKPOINT = OUT_DIR / "results.jsonl"
SCORES_CSV = OUT_DIR / "rescored_features.csv"
MERGED_CSV = OUT_DIR / "merged_features_for_gbm.csv"
OUT_METRICS = ROOT / "output" / "physician_metrics" / "AI_2000_metrics_rescored.xlsx"
OUT_JSON = ROOT / ".tmp" / "ai_2000_metrics_rescored.json"
CHONGQING = "重庆"

# GBM 实际使用的 36 维（与 Agent orchestrator / 模型 names 一致）
GBM_FEATS = [
    "a1", "a3", "a4", "a5", "a6", "a7", "a10", "a11", "a12", "a13", "a14", "a15", "a16",
    "b1", "b2", "b3", "b4", "b5", "b8", "b9", "b10", "b11", "b12", "b13", "b14", "b15",
    "e1", "e2", "e3", "e4", "e6", "e7", "e8", "e9", "e10", "e11",
]
ALL_A = [f"a{i}" for i in range(1, 17)]
ALL_B = [f"b{i}" for i in range(1, 17)]
ALL_E = [f"e{i}" for i in range(1, 14)]

sys.path.insert(0, str(AGENT))
from src.pipeline.orchestrator import PipelineOrchestrator  # noqa: E402


def resolve_image(file_path: str) -> Path:
    fp = Path(file_path)
    cand = FNA / fp
    if cand.exists():
        return cand
    parts = fp.parts
    if len(parts) > 1:
        cand2 = FNA / parts[0] / Path(*parts[1:])
        if cand2.exists():
            return cand2
    raise FileNotFoundError(file_path)


def load_done_ids() -> set[int]:
    done: set[int] = set()
    if not CHECKPOINT.exists():
        return done
    with CHECKPOINT.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("ok") and obj.get("question_id") is not None:
                done.add(int(obj["question_id"]))
    return done


def _gpt_score(parsed: dict, idx: int) -> float | None:
    item = parsed.get(f"score_{idx}", {})
    if isinstance(item, dict) and item.get("score") is not None:
        return float(item["score"])
    if isinstance(item, (int, float)):
        return float(item)
    return None


def _qc_score(parsed: dict, idx: int) -> float | None:
    names = [
        "specimen_adequacy",
        "cell_density",
        "cell_preservation",
        "staining_quality",
        "color_balance_contrast",
        "field_of_view_completeness",
        "magnification_appropriateness",
        "noise_and_artifacts",
        "background_cleanliness",
        "image_clarity",
        "integrity_of_key_structures",
        "comprehensive_quality_score",
        "diagnostic_utility",
    ]
    if not (1 <= idx <= len(names)):
        return None
    item = parsed.get(names[idx - 1], {})
    if isinstance(item, dict) and item.get("score") is not None:
        return float(item["score"])
    # also allow score_N keys
    item2 = parsed.get(f"score_{idx}", {})
    if isinstance(item2, dict) and item2.get("score") is not None:
        return float(item2["score"])
    return None


def _lenient_parse_numbered(text: str, max_n: int) -> dict[int, float]:
    """Fallback parser: '1. ...: 7 (...)' or '1. ...: [7] (...)'."""
    import re

    if not text:
        return {}
    t = text.replace("**", "").replace("__", "").replace("`", "").replace("：", ":")
    out: dict[int, float] = {}
    for m in re.finditer(
        r"(?m)^\s*(\d+)\.\s*[^:\n]{0,200}:\s*\[?(\d+(?:\.\d+)?)\]?",
        t,
    ):
        idx = int(m.group(1))
        if 1 <= idx <= max_n:
            out[idx] = float(m.group(2))
    return out


def features_from_result(result: dict) -> dict[str, float | None]:
    feats: dict[str, float | None] = {k: None for k in ALL_A + ALL_B + ALL_E}
    gpt4o = result.get("gpt_scores", {}).get("gpt-4o", {}).get("parsed") or {}
    gpt41 = result.get("gpt_scores", {}).get("gpt-4.1", {}).get("parsed") or {}
    qc = result.get("gemini_qc", {}).get("parsed") or {}

    for i in range(1, 17):
        feats[f"a{i}"] = _gpt_score(gpt4o, i)
        feats[f"b{i}"] = _gpt_score(gpt41, i)
    for i in range(1, 14):
        feats[f"e{i}"] = _qc_score(qc, i)

    # Lenient re-parse from raw if structured parse missed items
    raw4o = (result.get("gpt_scores", {}).get("gpt-4o") or {}).get("raw_response") or ""
    raw41 = (result.get("gpt_scores", {}).get("gpt-4.1") or {}).get("raw_response") or ""
    raw_qc = (result.get("gemini_qc") or {}).get("raw_response") or ""
    for i, v in _lenient_parse_numbered(raw4o, 16).items():
        if feats[f"a{i}"] is None:
            feats[f"a{i}"] = v
    for i, v in _lenient_parse_numbered(raw41, 16).items():
        if feats[f"b{i}"] is None:
            feats[f"b{i}"] = v
    for i, v in _lenient_parse_numbered(raw_qc, 13).items():
        if feats[f"e{i}"] is None:
            feats[f"e{i}"] = v

    # If gpt-4o refused / empty, copy b* → a*
    if all(feats[f"a{i}"] is None for i in range(1, 17)) and any(
        feats[f"b{i}"] is not None for i in range(1, 17)
    ):
        for i in range(1, 17):
            feats[f"a{i}"] = feats[f"b{i}"]

    return feats


def gbm_ready(feats: dict) -> bool:
    return all(feats.get(c) is not None for c in GBM_FEATS)


async def score_one(
    pipeline: PipelineOrchestrator,
    sem: asyncio.Semaphore,
    row: dict,
) -> dict:
    async with sem:
        qid = int(row["question_id"])
        local = resolve_image(row["file_path"])
        t0 = datetime.now().isoformat(timespec="seconds")
        try:
            result = await pipeline.process_image(str(local))
            feats = features_from_result(result)

            # Retry QC alone if truncated / incomplete
            if any(feats.get(f"e{i}") is None for i in (1, 2, 3, 4, 6, 7, 8, 9, 10, 11)):
                try:
                    qc_retry = await pipeline._evaluate_with_gemini(str(local))
                    result["gemini_qc"] = qc_retry
                    feats = features_from_result(result)
                except Exception as e:
                    result.setdefault("gemini_qc", {})["retry_error"] = str(e)

            # Retry gpt-4.1 alone if b* empty
            if all(feats.get(f"b{i}") is None for i in range(1, 17)):
                scorer41 = pipeline.gpt_scorers.get("gpt-4.1")
                if scorer41 is not None:
                    try:
                        r41 = await pipeline._score_with_gpt(scorer41, "gpt-4.1", str(local))
                        result.setdefault("gpt_scores", {})["gpt-4.1"] = r41
                        feats = features_from_result(result)
                    except Exception as e:
                        result.setdefault("gpt_scores", {}).setdefault("gpt-4.1", {})["retry_error"] = str(e)

            ok = gbm_ready(feats)
            out = {
                "ok": ok,
                "question_id": qid,
                "center": row["center"],
                "file_path": row["file_path"],
                "local_path": str(local),
                "truth": int(row["truth"]),
                "started_at": t0,
                "finished_at": datetime.now().isoformat(timespec="seconds"),
                "features": feats,
                "gpt4o_consequence": (result.get("gpt_scores", {}).get("gpt-4o", {}).get("parsed") or {}).get(
                    "consequence"
                ),
                "gpt4o_fallback": (result.get("gpt_scores", {}).get("gpt-4o", {}) or {}).get("fallback"),
                "raw_lens": {
                    "gpt-4o": len((result.get("gpt_scores", {}).get("gpt-4o") or {}).get("raw_response") or ""),
                    "gpt-4.1": len((result.get("gpt_scores", {}).get("gpt-4.1") or {}).get("raw_response") or ""),
                    "gemini": len((result.get("gemini_qc") or {}).get("raw_response") or ""),
                },
                "errors": {
                    "gpt-4o": (result.get("gpt_scores", {}).get("gpt-4o") or {}).get("error"),
                    "gpt-4.1": (result.get("gpt_scores", {}).get("gpt-4.1") or {}).get("error"),
                    "gemini": (result.get("gemini_qc") or {}).get("error"),
                },
            }
            if not ok:
                missing = [c for c in GBM_FEATS if feats.get(c) is None]
                out["missing_feats"] = missing
            return out
        except Exception as e:
            return {
                "ok": False,
                "question_id": qid,
                "center": row["center"],
                "file_path": row["file_path"],
                "truth": int(row["truth"]),
                "error": str(e),
                "finished_at": datetime.now().isoformat(timespec="seconds"),
            }


def append_checkpoint(obj: dict) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with CHECKPOINT.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n")


async def run_batch(
    limit: int | None,
    concurrency: int,
    only_qid: int | None,
    input_csv: Path,
) -> None:
    df = pd.read_csv(input_csv, dtype=str)
    rows = df.to_dict(orient="records")
    if only_qid is not None:
        rows = [r for r in rows if int(r["question_id"]) == only_qid]
    done = load_done_ids()
    pending = [r for r in rows if int(r["question_id"]) not in done]
    if limit is not None:
        pending = pending[:limit]

    print(
        f"[batch] input={input_csv.name} total={len(rows)} done_in_ckpt={len(done)} "
        f"pending={len(pending)} concurrency={concurrency}"
    )
    if not pending:
        print("[batch] nothing to do")
        return

    pipeline = PipelineOrchestrator(str(CONFIG))
    # force gemini model + higher token budget (QC lists get truncated at 1500)
    pipeline.gemini_qc.model = "gemini-2.5-pro"
    pipeline.gemini_qc.max_tokens = 4000
    for scorer in pipeline.gpt_scorers.values():
        scorer.max_tokens = max(int(scorer.max_tokens or 0), 2500)
    print(f"[api] base={pipeline.config['api']['base_url']} gemini={pipeline.gemini_qc.model}")
    print(f"[api] gpt models={list(pipeline.gpt_scorers)}")

    sem = asyncio.Semaphore(concurrency)
    completed = 0
    ok_n = 0

    # chunk gather to keep memory bounded
    chunk = max(concurrency * 2, 8)
    for i in range(0, len(pending), chunk):
        part = pending[i : i + chunk]
        tasks = [asyncio.create_task(score_one(pipeline, sem, r)) for r in part]
        for fut in asyncio.as_completed(tasks):
            obj = await fut
            append_checkpoint(obj)
            completed += 1
            if obj.get("ok"):
                ok_n += 1
            status = "OK" if obj.get("ok") else "FAIL"
            print(
                f"[{completed}/{len(pending)}] {status} qid={obj.get('question_id')} "
                f"center={obj.get('center')} err={obj.get('error') or obj.get('missing_feats')}"
            )

    print(f"[batch] finished ok={ok_n}/{len(pending)} checkpoint={CHECKPOINT}")


def export_scores_csv() -> pd.DataFrame:
    rows = []
    if not CHECKPOINT.exists():
        return pd.DataFrame()
    with CHECKPOINT.open(encoding="utf-8") as f:
        for line in f:
            obj = json.loads(line)
            if not obj.get("ok"):
                continue
            row = {
                "question_id": obj["question_id"],
                "center": obj["center"],
                "file_path": obj["file_path"],
                "truth": obj["truth"],
                "source": "rescored",
            }
            row.update(obj.get("features") or {})
            rows.append(row)
    # keep last success per qid
    by_qid: dict[int, dict] = {}
    for r in rows:
        by_qid[int(r["question_id"])] = r
    df = pd.DataFrame(by_qid.values())
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(SCORES_CSV, index=False, encoding="utf-8-sig")
    print(f"[export] rescored rows={len(df)} -> {SCORES_CSV}")
    return df


def load_honest_matched() -> pd.DataFrame:
    """Rebuild honest-matched feature rows from prior matching logic + score CSVs."""
    sys.path.insert(0, str(ROOT))
    from scripts.diagnose_fujian_and_honest_auc import load_prod, load_tables, match_all

    web = load_prod()
    tables = load_tables()
    matched, unmatched = match_all(web, tables)
    matched = matched.copy()
    matched["source"] = "honest_existing"
    # refresh unmatched list for future rescore fills
    if not unmatched.empty:
        unmatched.to_csv(UNMATCHED_CSV, index=False, encoding="utf-8-sig")
        print(
            f"[honest] matched={len(matched)} unmatched={len(unmatched)} "
            f"-> {UNMATCHED_CSV}"
        )
        print(unmatched["center"].value_counts().to_string())
    else:
        print(f"[honest] matched={len(matched)} unmatched=0")
    return matched


def merge_and_predict() -> dict:
    rescored = export_scores_csv()
    honest = load_honest_matched()
    # align columns
    for c in ALL_A + ALL_B + ALL_E:
        if c not in honest.columns:
            honest[c] = None
        if not rescored.empty and c not in rescored.columns:
            rescored[c] = None

    keep = ["question_id", "center", "file_path", "truth", "source"] + ALL_A + ALL_B + ALL_E
    honest2 = honest[[c for c in keep if c in honest.columns]].copy()
    honest2["question_id"] = pd.to_numeric(honest2["question_id"], errors="coerce")
    for c in GBM_FEATS:
        honest2[c] = pd.to_numeric(honest2[c], errors="coerce")
    # 只保留特征齐全的诚实匹配；缺特征的留给 rescored 补
    honest_complete = honest2.dropna(subset=GBM_FEATS + ["truth", "question_id"]).copy()
    print(
        f"[honest] raw={len(honest2)} feature_complete={len(honest_complete)} "
        f"dropped_incomplete={len(honest2) - len(honest_complete)}"
    )

    if rescored.empty:
        merged = honest_complete
    else:
        rescored2 = rescored[keep].copy()
        rescored2["question_id"] = pd.to_numeric(rescored2["question_id"], errors="coerce")
        for c in GBM_FEATS:
            rescored2[c] = pd.to_numeric(rescored2[c], errors="coerce")
        rescored2 = rescored2.dropna(subset=GBM_FEATS + ["truth", "question_id"]).copy()
        honest_ids = set(honest_complete["question_id"].astype(int))
        before_r = len(rescored2)
        rescored_fill = rescored2[~rescored2["question_id"].isin(honest_ids)].copy()
        print(
            f"[merge] prefer honest: keep_honest={len(honest_complete)} "
            f"rescored_fill={len(rescored_fill)} (dropped overlap {before_r - len(rescored_fill)})"
        )
        merged = pd.concat([honest_complete, rescored_fill], ignore_index=True)

    before = len(merged)
    merged = merged.drop_duplicates(subset=["question_id"], keep="first").copy()
    merged.to_csv(MERGED_CSV, index=False, encoding="utf-8-sig")
    print(f"[merge] before={before} after_dedupe={len(merged)} -> {MERGED_CSV}")
    if "source" in merged.columns:
        print(merged.groupby(["center", "source"]).size().to_string())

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
        raise SystemExit("H2O not running")

    model = h2o.load_model(str(FNA / "models" / "GBM_grid_1_AutoML_1_20251209_00134_model_61"))
    feat = [n for n in model._model_json["output"]["names"] if n != "GROUP"]
    hf = H2OFrame(merged[feat])
    pred = model.predict(hf).as_data_frame()
    prob = pred["p1"].values if "p1" in pred.columns else pred.iloc[:, -1].values
    y = merged["truth"].astype(int).values
    yhat = (prob >= 0.5).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, yhat, labels=[0, 1]).ravel()

    def _auc(yy, pp):
        if len(set(yy.tolist())) < 2:
            return None
        return float(roc_auc_score(yy, pp))

    by_source = {}
    if "source" in merged.columns:
        for src, g in merged.assign(p1=prob).groupby("source"):
            yy = g["truth"].astype(int).values
            by_source[src] = {
                "n": int(len(g)),
                "auc": _auc(yy, g["p1"].values),
                "mal": int((yy == 1).sum()),
                "ben": int((yy == 0).sum()),
            }

    by_center = {}
    for center, g in merged.assign(p1=prob).groupby("center"):
        yy = g["truth"].astype(int).values
        by_center[center] = {
            "n": int(len(g)),
            "auc": _auc(yy, g["p1"].values),
            "mal": int((yy == 1).sum()),
            "ben": int((yy == 0).sum()),
            "src": g["source"].value_counts().to_dict() if "source" in g.columns else {},
        }

    metrics = {
        "mode": "prefer_honest_fill_rescored",
        "n": int(len(y)),
        "benign": int((y == 0).sum()),
        "malignant": int((y == 1).sum()),
        "auc": float(roc_auc_score(y, prob)),
        "accuracy": float(accuracy_score(y, yhat)),
        "sensitivity": float(tp / (tp + fn)) if (tp + fn) else None,
        "specificity": float(tn / (tn + fp)) if (tn + fp) else None,
        "ppv": float(tp / (tp + fp)) if (tp + fp) else None,
        "npv": float(tn / (tn + fn)) if (tn + fn) else None,
        "honest_n": int((merged["source"] == "honest_existing").sum()) if "source" in merged.columns else None,
        "rescored_n": int((merged["source"] == "rescored").sum()) if "source" in merged.columns else None,
        "by_source": by_source,
        "by_center": by_center,
    }
    OUT_JSON.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "AI汇总_原始分优先"
    for k, v in metrics.items():
        if k in ("by_source", "by_center"):
            ws.append([k, json.dumps(v, ensure_ascii=False)])
        else:
            ws.append([k, v])
    OUT_METRICS.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT_METRICS)
    print(f"[metrics] AUC={metrics['auc']:.4f} n={metrics['n']} "
          f"honest={metrics['honest_n']} rescored={metrics['rescored_n']} -> {OUT_METRICS}")
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None, help="only score first N pending")
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--qid", type=int, default=None, help="score a single question_id")
    parser.add_argument("--score-only", action="store_true")
    parser.add_argument("--predict-only", action="store_true")
    parser.add_argument("--smoke", action="store_true", help="score 1 image then exit")
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="待评分 CSV（默认 unmatched；可用 honest_non_cq_for_rescore.csv）",
    )
    parser.add_argument(
        "--honest-non-cq",
        action="store_true",
        help="快捷：对重庆+已重评之外的诚实匹配图重评",
    )
    args = parser.parse_args()

    if args.predict_only:
        merge_and_predict()
        return 0

    if args.input is not None:
        input_csv = args.input
    elif args.honest_non_cq:
        input_csv = HONEST_NON_CQ_CSV
    else:
        input_csv = UNMATCHED_CSV
    if not input_csv.exists():
        raise SystemExit(f"缺少输入 CSV: {input_csv}")

    limit = 1 if args.smoke else args.limit
    asyncio.run(
        run_batch(
            limit=limit,
            concurrency=args.concurrency,
            only_qid=args.qid,
            input_csv=input_csv,
        )
    )

    if not args.score_only and not args.smoke:
        merge_and_predict()
    elif args.smoke:
        export_scores_csv()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
