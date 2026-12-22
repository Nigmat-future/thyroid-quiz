"""教学图映射与对照关系，使用 Node 验证浏览器读取的同一个数据模块。"""

import shutil
import subprocess
from pathlib import Path

import pytest


def test_guide_categories_and_pairs(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for the teaching guide module")

    url = (Path(__file__).parents[1] / "web/js/teach_guide_data.js").as_uri()
    script = tmp_path / "guide.mjs"
    script.write_text(
        f'import {{ slides, groups, comparisonFor }} from "{url}";\n'
        + """
import assert from "node:assert/strict";
assert.deepEqual(slides.map(s => s.id), [1,2,3,4,5,6,7,8,9,10]);
assert.deepEqual(groups.map(g => [g.label, g.items.map(s => s.id)]), [
  ["良性", [1,2]],
  ["恶性", [3,4,5,6,7,8,9,10]],
]);
for (const slide of slides) {
  const pair = comparisonFor(slide);
  assert.equal(pair.benign.kind, "benign");
  assert.equal(pair.malignant.kind, "malignant");
  assert.equal(pair[slide.kind], slide);
  assert.ok(slide.name && slide.title && slide.cue && slide.summary && slide.points.length);
}
assert.equal(comparisonFor(slides[0]).malignant.id, 8);
assert.equal(comparisonFor(slides[1]).malignant.id, 5);
""",
        encoding="utf-8",
    )
    subprocess.run([node, str(script)], check=True)
