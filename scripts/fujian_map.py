# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas"]
# ///
"""福建 filename↔score_id 映射加载与校验。

优先读：
  .tmp/fujian_image_score_map.csv
若不存在则返回空映射。
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MAP_CSV = ROOT / ".tmp" / "fujian_image_score_map.csv"
SCORE_CSV = Path(r"D:\Desktop\项目\FNA\所有的评分数据") / "C筛选后12.8-fujian_三合一（福建）.csv"


def load_fujian_filename_map() -> dict[str, str]:
    """Return lowercase filename -> score_id."""
    if not MAP_CSV.exists():
        return {}
    df = pd.read_csv(MAP_CSV, dtype=str)
    # flexible column names
    cols = {c.lower().strip(): c for c in df.columns}
    fn_col = next(
        (cols[k] for k in ("filename", "file", "file_name", "name", "object") if k in cols),
        None,
    )
    id_col = next(
        (cols[k] for k in ("score_id", "id", "scoreid", "sid") if k in cols),
        None,
    )
    if not fn_col or not id_col:
        raise SystemExit(
            f"福建映射表缺少 filename/score_id 列: {list(df.columns)} @ {MAP_CSV}"
        )
    out: dict[str, str] = {}
    for _, r in df.iterrows():
        fn = str(r[fn_col]).strip()
        sid = str(r[id_col]).strip()
        if not fn or not sid or fn.startswith("#"):
            continue
        # accept full path or basename
        fn = Path(fn).name.lower()
        out[fn] = sid
    return out


def validate_map(mapping: dict[str, str]) -> dict:
    if not mapping:
        return {"n": 0, "in_score_table": 0, "missing_score_ids": []}
    score_ids = set(pd.read_csv(SCORE_CSV, dtype=str)["ID"].astype(str))
    missing = sorted({sid for sid in mapping.values() if sid not in score_ids})
    return {
        "n": len(mapping),
        "in_score_table": len(mapping) - len([1 for s in mapping.values() if s not in score_ids]),
        "missing_score_ids_n": len(missing),
        "missing_score_ids_sample": missing[:20],
        "map_path": str(MAP_CSV),
    }


if __name__ == "__main__":
    m = load_fujian_filename_map()
    print(validate_map(m))
