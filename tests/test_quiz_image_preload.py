from __future__ import annotations

import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest


def test_preload_upcoming_images_requests_the_next_three(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to exercise the browser image preload module")

    module_url = (Path(__file__).parents[1] / "web" / "js" / "image_preload.js").as_uri()
    script = tmp_path / "preload_test.mjs"
    script.write_text(
        textwrap.dedent(
            f"""
            import assert from "node:assert/strict";
            import {{
              clearImagePreloadCache,
              getPreloadedImageUrls,
              preloadUpcomingQuestionImages,
              preloadNextQuestionImage,
            }} from {module_url!r};

            const loaded = [];
            class FakeImage {{
              set decoding(value) {{
                this._decoding = value;
              }}
              set src(value) {{
                loaded.push({{ src: value, decoding: this._decoding }});
              }}
            }}

            const makeImage = () => new FakeImage();
            const questions = [
              {{ image_url: "/storage/images/a.jpg" }},
              {{ image_url: "/storage/images/b.jpg" }},
              {{ image_url: "/storage/images/c.jpg" }},
              {{ image_url: "/storage/images/d.jpg" }},
              {{ image_url: "/storage/images/e.jpg" }},
            ];

            clearImagePreloadCache();

            assert.equal(preloadUpcomingQuestionImages(questions, 0, 3, makeImage), 3);
            assert.deepEqual(loaded.map((item) => item.src), [
              "/storage/images/b.jpg",
              "/storage/images/c.jpg",
              "/storage/images/d.jpg",
            ]);
            assert.equal(loaded[0].decoding, "async");

            assert.equal(preloadUpcomingQuestionImages(questions, 0, 3, makeImage), 0);
            assert.deepEqual(getPreloadedImageUrls(), [
              "/storage/images/b.jpg",
              "/storage/images/c.jpg",
              "/storage/images/d.jpg",
            ]);

            assert.equal(preloadUpcomingQuestionImages(questions, 1, 3, makeImage), 1);
            assert.deepEqual(getPreloadedImageUrls(), [
              "/storage/images/b.jpg",
              "/storage/images/c.jpg",
              "/storage/images/d.jpg",
              "/storage/images/e.jpg",
            ]);

            assert.equal(preloadUpcomingQuestionImages(questions, 4, 3, makeImage), 0);

            clearImagePreloadCache();
            loaded.length = 0;
            assert.equal(preloadNextQuestionImage(questions, 0, makeImage), true);
            assert.deepEqual(loaded.map((item) => item.src), ["/storage/images/b.jpg"]);
            """
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [node, str(script)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
