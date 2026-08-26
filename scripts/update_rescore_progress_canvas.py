# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas"]
# ///
"""Refresh AI rescore progress canvas from checkpoint + input CSV."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
INPUT_CSV = ROOT / ".tmp" / "honest_non_cq_for_rescore.csv"
CHECKPOINT = ROOT / ".tmp" / "rescore_45dim" / "results.jsonl"
SNAP_PATH = ROOT / ".tmp" / "rescore_progress_snapshot.json"
CANVAS = Path.home() / ".cursor" / "projects" / "f-Web" / "canvases" / "ai-rescore-progress.canvas.tsx"


def build_snapshot() -> dict:
    ids_df = pd.read_csv(INPUT_CSV, dtype=str)
    ids = {int(x) for x in ids_df["question_id"]}
    meta = {int(r["question_id"]): r["center"] for r in ids_df.to_dict("records")}
    todo_c = Counter(meta.values())

    latest: dict[int, dict] = {}
    first_ok_ts: str | None = None
    last_ok_ts: str | None = None
    if CHECKPOINT.exists():
        for line in CHECKPOINT.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            o = json.loads(line)
            qid = o.get("question_id")
            if qid is None:
                continue
            qid = int(qid)
            if qid not in ids:
                continue
            latest[qid] = o
            if o.get("ok"):
                t = o.get("finished_at") or o.get("started_at")
                if t:
                    if first_ok_ts is None or t < first_ok_ts:
                        first_ok_ts = t
                    if last_ok_ts is None or t > last_ok_ts:
                        last_ok_ts = t

    ok_ids = {q for q, o in latest.items() if o.get("ok")}
    fail_only = {q for q, o in latest.items() if not o.get("ok")} - ok_ids
    by_ok = Counter((latest[q].get("center") or meta[q]) for q in ok_ids)
    by_fail = Counter((latest[q].get("center") or meta[q]) for q in fail_only)

    rate = None
    eta_min = None
    if first_ok_ts and last_ok_ts and len(ok_ids) >= 2:
        try:
            dt = (datetime.fromisoformat(last_ok_ts) - datetime.fromisoformat(first_ok_ts)).total_seconds()
            if dt > 0:
                rate = len(ok_ids) / dt * 60
                pending = len(ids) - len(ok_ids)
                eta_min = pending / rate if rate else None
        except ValueError:
            pass

    status = "running"
    if len(ok_ids) >= len(ids):
        status = "done"
    elif len(ok_ids) == 0:
        status = "starting"

    return {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "status": status,
        "total": len(ids),
        "done": len(ok_ids),
        "pending": len(ids) - len(ok_ids),
        "failed": len(fail_only),
        "pct": round(100 * len(ok_ids) / len(ids), 1) if ids else 0.0,
        "rate_per_min": round(rate, 2) if rate else None,
        "eta_min": round(eta_min, 1) if eta_min else None,
        "first_ok": first_ok_ts,
        "last_ok": last_ok_ts,
        "concurrency": 40,
        "models": ["gpt-4o", "gpt-4.1", "gemini-2.5-pro"],
        "scope": "南昌 / 赣人民 / 赣医 / 苏州（重庆+已重评之外）",
        "centers": [
            {
                "center": c,
                "total": todo_c[c],
                "done": by_ok.get(c, 0),
                "failed": by_fail.get(c, 0),
                "pending": todo_c[c] - by_ok.get(c, 0),
                "pct": round(100 * by_ok.get(c, 0) / todo_c[c], 1) if todo_c[c] else 0.0,
            }
            for c in sorted(todo_c.keys())
        ],
    }


def render_canvas(snap: dict) -> str:
    data_json = json.dumps(snap, ensure_ascii=False, indent=2)
    return f'''import {{
  BarChart,
  Callout,
  Card,
  CardBody,
  CardHeader,
  Divider,
  Grid,
  H1,
  H2,
  Pill,
  Row,
  Stack,
  Stat,
  Table,
  Text,
  UsageBar,
}} from "cursor/canvas";

/** Auto-refreshed by scripts/update_rescore_progress_canvas.py — do not edit DATA by hand. */
const DATA = {data_json} as const;

function etaLabel(min: number | null): string {{
  if (min == null) return "—";
  if (min < 1) return "<1 min";
  if (min < 60) return `~${{Math.round(min)}} min`;
  const h = Math.floor(min / 60);
  const m = Math.round(min % 60);
  return `~${{h}}h ${{m}}m`;
}}

export default function AiRescoreProgress() {{
  const pct = DATA.pct;
  const rate = DATA.rate_per_min;
  const eta = DATA.eta_min;

  return (
    <Stack gap={{20}}>
      <Stack gap={{6}}>
        <Row gap={{10}} align="center">
          <H1>AI 45-dim rescore</H1>
          <Pill active>{{DATA.status}}</Pill>
        </Row>
        <Text tone="secondary">{{DATA.scope}}</Text>
        <Text tone="tertiary" size="small">
          Updated {{DATA.updated_at}} · concurrency {{DATA.concurrency}} · {{DATA.models.join(" + ")}}
        </Text>
      </Stack>

      <UsageBar
        total={{DATA.total}}
        topLeftLabel={{`${{pct}}% complete`}}
        topRightLabel={{`${{DATA.done.toLocaleString()}} / ${{DATA.total.toLocaleString()}}`}}
        segments={{[
          {{ id: "done", value: DATA.done, color: "green" }},
          {{ id: "failed", value: DATA.failed, color: "orange" }},
        ]}}
      />

      <Grid columns={{4}} gap={{12}}>
        <Stat value={{String(DATA.done)}} label="Done" tone="success" />
        <Stat value={{String(DATA.pending)}} label="Pending" />
        <Stat value={{rate != null ? `${{rate}}/min` : "—"}} label="Throughput" />
        <Stat value={{etaLabel(eta)}} label="ETA" tone={{DATA.status === "done" ? "success" : "info"}} />
      </Grid>

      {{DATA.failed > 0 ? (
        <Callout tone="warning" title="Failed images">
          {{DATA.failed}} images still missing GBM-ready features after retries. They remain pending until a later OK overwrite.
        </Callout>
      ) : null}}

      <Card>
        <CardHeader trailing={{<Text tone="tertiary" size="small">Source: results.jsonl ∩ honest_non_cq</Text>}}>
          Per-center progress
        </CardHeader>
        <CardBody>
          <Table
            headers={{["Center", "Done", "Pending", "Failed", "Total", "%"]}}
            rows={{DATA.centers.map((c) => [
              c.center,
              String(c.done),
              String(c.pending),
              String(c.failed),
              String(c.total),
              `${{c.pct}}%`,
            ])}}
            rowTone={{DATA.centers.map((c) => (c.pending === 0 ? "success" : undefined))}}
          />
        </CardBody>
      </Card>

      <Stack gap={{8}}>
        <H2>Done by center</H2>
        <BarChart
          categories={{DATA.centers.map((c) => c.center)}}
          series={{[
            {{ name: "Done", data: DATA.centers.map((c) => c.done), tone: "success" }},
            {{ name: "Pending", data: DATA.centers.map((c) => c.pending), tone: "neutral" }},
          ]}}
          height={{220}}
        />
        <Text tone="tertiary" size="small">
          Bars = completed vs remaining API rescores per center (not GBM AUC).
        </Text>
      </Stack>

      <Divider />
      <Text tone="tertiary" size="small">
        Keep: 重庆 honest + prior API rescored. This job replaces honest scores for the four centers above, then merge+GBM.
        {{DATA.last_ok ? ` Last OK at ${{DATA.last_ok}}.` : ""}}
      </Text>
    </Stack>
  );
}}
'''


def main() -> int:
    snap = build_snapshot()
    SNAP_PATH.parent.mkdir(parents=True, exist_ok=True)
    SNAP_PATH.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    CANVAS.parent.mkdir(parents=True, exist_ok=True)
    CANVAS.write_text(render_canvas(snap), encoding="utf-8")
    print(
        f"[ok] {snap['done']}/{snap['total']} ({snap['pct']}%) "
        f"pending={snap['pending']} eta_min={snap['eta_min']} -> {CANVAS}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
