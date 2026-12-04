"""Image-based re-audit of flagged AI explanations by Gemini 4 Hydrogen (multiple auditors).

The 218 bank-v2 items flagged needs_review in output/teach_bank_v2/ai_text_audit were rewritten
from the first Gemini run's per-feature notes without anyone looking at the images. Here each
item is sent with its image to N independent Gemini auditors. Each auditor sees the FIXED
calibrated 5-level verdict, the earlier 16-dim notes and the current explanation, judges whether
the visible morphology supports the verdict, audits the current text, and writes an
image-grounded explanation consistent with the verdict (same rules as the earlier text audit).
Ground truth is never sent.

Outputs (output/teach_bank_v2/gemini_reaudit/):
    prompt_template.txt, reaudit_raw.jsonl (checkpoint, one line per auditor call),
    reaudit_summary.csv, gemini_corrections_by_sha256.json, README.md

Usage (Miniconda python, repo root):
    python -m scripts.gemini_reaudit_ai_text --auditors 3 --concurrency 16
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import csv
import json
import random
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "output" / "teach_bank_v2"
AUDIT_DIR = BANK / "ai_text_audit"
OUT_DIR = BANK / "gemini_reaudit"
STORAGE_IMAGES = Path(r"F:\甲状腺Web\storage\images")
CONFIG = Path(
    r"F:\甲状腺Web\.claude\worktrees\ai-teaching-assessment-site-8f16d6\.tmp\zenmux_config.yaml"
)
PROMPT_VERSION = "gemini4_reaudit_v1"

sys.path.insert(0, str(AUDIT_DIR))
from text_rules import validate  # noqa: E402

DIM_NAMES = {
    1: "乳头状/单层片状排列", 2: "洋葱皮样/漩涡状结构", 3: "核增大拥挤与模塑", 4: "核形卵圆/不规则",
    5: "核纵沟", 6: "核内假包涵体", 7: "染色质淡染/毛玻璃样", 8: "核膜增厚/不规则",
    9: "边集小核仁", 10: "砂粒体", 11: "多核巨细胞", 12: "背景胶质",
    13: "鞋钉样细胞", 14: "胞质嗜酸性变", 15: "鳞状化生", 16: "组织细胞样细胞",
}
LABEL_RULES = {
    "确定不是癌": ("形态学支持良性", "definite benign: no hedging words (倾向/可能/可疑/考虑/不除外/难以)"),
    "倾向不是癌": ("倾向良性", "leaning benign: must not sound definite (no 符合良性/支持良性/确定)"),
    "不确定": (
        "良恶性难以确定",
        "indeterminate: weigh both sides with 但 or 虽, never commit to a side "
        "(no 倾向良性/倾向恶性/符合/支持/考虑/判断为)",
    ),
    "倾向是癌": ("倾向恶性", "leaning malignant: must not sound definite (no 符合恶性/确定/典型乳头状癌)"),
    "确定是癌": ("符合恶性", "definite malignant: no hedging words (倾向/可能/可疑/考虑/不除外/难以)"),
}

PROMPT_TEMPLATE = """You are a senior thyroid cytopathologist auditing the student-facing explanation of a teaching AI for ONE thyroid FNA cytology ROI image (educational research use). Look at the image carefully yourself.

The teaching system has already FIXED the 5-level verdict for this image: 「{label}」. You cannot change it. Your job is to audit, and rewrite where needed, the short explanation students see, so that it (a) agrees with the verdict in direction and strength and (b) states only morphology that is actually visible in this image.

Reference material (it may contain errors; trust the image over it):
- Earlier per-feature notes for this image (16 cytological dimensions, score 0-10 and note):
{dims}
- Current explanation shown to students:
  features: {features}
  rationale: {rationale}

Do the following:
1. List what you can actually see that points toward malignancy (papillary-carcinoma nuclear features, architecture, etc.) and what points toward benignity. Do not invent findings.
2. image_support: does the visible morphology support the fixed verdict? "supports" (clear support), "partial" (only weak or nonspecific support), or "contradicts" (the image points the other way).
3. current_text_audit: "ok" (consistent and grounded in the image), "weak" (consistent but rests on nonspecific or empty statements), or "wrong" (states something not visible, or argues the other side).
4. Write the final explanation in Chinese, consistent with the verdict:
   - exactly 3 features, each at most 26 Chinese characters, no trailing 。, each a concrete observation visible in this image; prefer observations that support the verdict; for 不确定 give at least one observation on each side;
   - rationale: 1-2 sentences, at most 90 Chinese characters, must start with 「{opener}」; strength rule: {strength};
   - never mention or hint at the true diagnosis or pathology result, the model, calibration, probabilities, scores, percentages, "AI", Bethesda, dimension numbers, or the verdict words 确定是癌/倾向是癌/不确定/倾向不是癌/确定不是癌 themselves;
   - if the image contradicts the verdict, still write the most cautious honest text you can that does not argue against the verdict, and set image_support to "contradicts".

Return ONLY valid JSON with this exact structure (no markdown fence, no extra text):
{{
  "visible_malignant_findings": ["<中文，每条不超过20字>"],
  "visible_benign_findings": ["<中文，每条不超过20字>"],
  "image_support": "<supports|partial|contradicts>",
  "current_text_audit": "<ok|weak|wrong>",
  "current_text_problems": "<中文，一句话；没有问题写“无”>",
  "features": ["<特征1>", "<特征2>", "<特征3>"],
  "rationale": "<以「{opener}」开头的1-2句中文>",
  "note_for_researcher": "<中文，一句话，可写图像质量或判读难点>"
}}"""


def load_items() -> list[dict[str, Any]]:
    corrections = json.loads((AUDIT_DIR / "corrections_by_sha256.json").read_text(encoding="utf-8"))
    with (BANK / "manifest_v2.csv").open(encoding="utf-8-sig", newline="") as f:
        bank = {r["sha256"]: r for r in csv.DictReader(f)}
    packets: dict[str, dict] = {}
    for path in sorted((AUDIT_DIR / "work" / "batches").glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                packets[rec["sha256"]] = rec
    items = []
    for sha, rec in sorted(corrections.items()):
        if sha not in bank or not rec.get("needs_review"):
            continue
        pk = packets.get(sha)
        if pk is None:
            raise RuntimeError(f"missing evidence packet for {sha}")
        items.append(
            {
                "sha256": sha,
                "label": rec["label"],
                "features": rec["features"],
                "rationale": rec["rationale"],
                "dims": pk["dims"],
            }
        )
    return items


def build_prompt(item: dict[str, Any]) -> str:
    dims = "\n".join(
        f"  {int(k):>2}. {DIM_NAMES[int(k)]}: {v[0]} / {v[1]}"
        for k, v in sorted(item["dims"].items(), key=lambda kv: int(kv[0]))
    )
    opener, strength = LABEL_RULES[item["label"]]
    return PROMPT_TEMPLATE.format(
        label=item["label"],
        dims=dims,
        features=" / ".join(item["features"]),
        rationale=item["rationale"],
        opener=opener,
        strength=strength,
    )


def image_path(sha: str) -> Path:
    for p in (STORAGE_IMAGES / sha[:2]).glob(f"{sha}.*"):
        if p.is_file():
            return p
    raise FileNotFoundError(sha)


def extract_json(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        return json.loads(m.group(1))
    s, e = text.find("{"), text.rfind("}")
    if s != -1 and e > s:
        return json.loads(text[s : e + 1])
    raise ValueError("no JSON object in response")


def check_output(label: str, obj: dict[str, Any]) -> dict[str, Any]:
    support = str(obj.get("image_support", "")).strip().lower()
    if support not in {"supports", "partial", "contradicts"}:
        raise ValueError(f"bad image_support: {support!r}")
    audit = str(obj.get("current_text_audit", "")).strip().lower()
    feats = [str(x).strip().rstrip("。") for x in obj.get("features") or []]
    rationale = str(obj.get("rationale", "")).strip()
    return {
        "image_support": support,
        "current_text_audit": audit,
        "current_text_problems": str(obj.get("current_text_problems", "")).strip(),
        "visible_malignant_findings": [str(x) for x in obj.get("visible_malignant_findings") or []],
        "visible_benign_findings": [str(x) for x in obj.get("visible_benign_findings") or []],
        "features": feats,
        "rationale": rationale,
        "note_for_researcher": str(obj.get("note_for_researcher", "")).strip(),
        "validation_errors": validate(label, feats, rationale),
    }


async def audit_once(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    cfg: dict,
    item: dict[str, Any],
    auditor: int,
    temperature: float,
    max_retries: int = 5,
) -> dict[str, Any]:
    sha = item["sha256"]
    b64 = await asyncio.to_thread(lambda: base64.b64encode(image_path(sha).read_bytes()).decode())
    payload = {
        "model": cfg["model"],
        "temperature": temperature,
        "max_tokens": 8192,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": build_prompt(item)},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            }
        ],
    }
    headers = {"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"}
    async with sem:
        t0 = time.perf_counter()
        last = ""
        for attempt in range(max_retries):
            try:
                resp = await client.post("/chat/completions", headers=headers, json=payload)
                if resp.status_code in (429, 500, 502, 503, 504):
                    raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
                resp.raise_for_status()
                body = resp.json()
                content = (body.get("choices") or [{}])[0].get("message", {}).get("content") or ""
                parsed = check_output(item["label"], extract_json(content))
                return {
                    "ok": True, "sha256": sha, "auditor": auditor, "label": item["label"],
                    "model": cfg["model"], "prompt_version": PROMPT_VERSION,
                    "latency_s": round(time.perf_counter() - t0, 2),
                    "usage": body.get("usage") or {}, "parsed": parsed,
                    "finished_at": datetime.now().isoformat(timespec="seconds"),
                }
            except Exception as exc:  # noqa: BLE001
                last = f"{type(exc).__name__}: {exc}"
                if attempt < max_retries - 1:
                    await asyncio.sleep(min(40.0, 1.5 * 2**attempt + random.random()))
        return {"ok": False, "sha256": sha, "auditor": auditor, "label": item["label"], "error": last}


async def run(items: list[dict[str, Any]], auditors: int, concurrency: int, temperature: float) -> None:
    raw = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["api"]
    cfg = {"model": raw["model"], "api_key": raw["api_key"]}
    ckpt = OUT_DIR / "reaudit_raw.jsonl"
    done: set[tuple[str, int]] = set()
    if ckpt.exists():
        for line in ckpt.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                if rec.get("ok"):
                    done.add((rec["sha256"], rec["auditor"]))
    jobs = [(it, a) for it in items for a in range(1, auditors + 1) if (it["sha256"], a) not in done]
    print(f"items={len(items)} auditors={auditors} pending_calls={len(jobs)} model={cfg['model']}", flush=True)
    sem = asyncio.Semaphore(concurrency)
    limits = httpx.Limits(max_connections=concurrency + 8, max_keepalive_connections=concurrency)
    n_ok = n_err = 0
    async with httpx.AsyncClient(
        base_url=str(raw["base_url"]).rstrip("/"), limits=limits, timeout=httpx.Timeout(240.0)
    ) as client:
        tasks = [asyncio.create_task(audit_once(client, sem, cfg, it, a, temperature)) for it, a in jobs]
        with ckpt.open("a", encoding="utf-8") as fh:
            for fut in asyncio.as_completed(tasks):
                rec = await fut
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fh.flush()
                n_ok += rec["ok"]
                n_err += not rec["ok"]
                if (n_ok + n_err) % 25 == 0:
                    print(f"  {n_ok + n_err}/{len(jobs)} ok={n_ok} err={n_err}", flush=True)
    print(f"done ok={n_ok} err={n_err}", flush=True)


def summarize(items: list[dict[str, Any]], auditors: int) -> dict[str, Any]:
    by_sha: dict[str, list[dict]] = {}
    cost = 0.0
    for line in (OUT_DIR / "reaudit_raw.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("ok"):
            by_sha.setdefault(rec["sha256"], {})
            by_sha[rec["sha256"]][rec["auditor"]] = rec  # last write wins per auditor
            cost += float((rec.get("usage") or {}).get("cost") or 0)
    rows, corrections = [], {}
    for it in items:
        recs = [r["parsed"] for _, r in sorted(by_sha.get(it["sha256"], {}).items())]
        votes = Counter(r["image_support"] for r in recs)
        top, n_top = (votes.most_common(1)[0] if votes else ("", 0))
        majority = top if n_top * 2 > len(recs) else ("partial" if recs else "")
        valid = [r for r in recs if not r["validation_errors"]]
        chosen = next((r for r in valid if r["image_support"] == majority), valid[0] if valid else None)
        audits = Counter(r["current_text_audit"] for r in recs)
        rows.append(
            {
                "sha256": it["sha256"], "label": it["label"], "n_auditors": len(recs),
                "votes": ";".join(f"{k}:{v}" for k, v in sorted(votes.items())),
                "majority_support": majority,
                "current_text_audit": ";".join(f"{k}:{v}" for k, v in sorted(audits.items())),
                "n_valid_texts": len(valid), "chosen": int(chosen is not None),
                "new_features": " / ".join(chosen["features"]) if chosen else "",
                "new_rationale": chosen["rationale"] if chosen else "",
                "old_features": " / ".join(it["features"]), "old_rationale": it["rationale"],
            }
        )
        if chosen is not None:
            corrections[it["sha256"]] = {
                "features": chosen["features"], "rationale": chosen["rationale"], "label": it["label"],
                "image_support": majority, "votes": dict(votes),
                "needs_review": majority == "contradicts",
                "visible_malignant_findings": chosen["visible_malignant_findings"],
                "visible_benign_findings": chosen["visible_benign_findings"],
                "note_for_researcher": chosen["note_for_researcher"],
                "previous_features": it["features"], "previous_rationale": it["rationale"],
            }
    with (OUT_DIR / "reaudit_summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    (OUT_DIR / "gemini_corrections_by_sha256.json").write_text(
        json.dumps(corrections, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    stats = {
        "items": len(items),
        "fully_audited": sum(r["n_auditors"] == auditors for r in rows),
        "majority_support": dict(Counter(r["majority_support"] for r in rows)),
        "majority_by_label": {
            lab: dict(Counter(r["majority_support"] for r in rows if r["label"] == lab))
            for lab in sorted({r["label"] for r in rows})
        },
        "with_valid_text": len(corrections),
        "cost_usd": round(cost, 3),
    }
    (OUT_DIR / "reaudit_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), "utf-8")
    return stats


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--auditors", type=int, default=3)
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--temperature", type=float, default=0.3)
    ap.add_argument("--limit", type=int, default=0, help="only the first N items (dry run)")
    ap.add_argument("--summarize-only", action="store_true")
    args = ap.parse_args(argv)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    items = load_items()
    if args.limit:
        items = items[: args.limit]
    (OUT_DIR / "prompt_template.txt").write_text(PROMPT_TEMPLATE, encoding="utf-8")
    if not args.summarize_only:
        asyncio.run(run(items, args.auditors, args.concurrency, args.temperature))
    print(json.dumps(summarize(items, args.auditors), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
