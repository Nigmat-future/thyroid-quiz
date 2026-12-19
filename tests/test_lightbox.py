from __future__ import annotations

import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

MODULE = (Path(__file__).parents[1] / "web" / "js" / "lightbox.js").as_uri()


def run_node(tmp_path: Path, body: str) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to exercise the lightbox module")

    script = tmp_path / "lightbox_test.mjs"
    script.write_text(
        textwrap.dedent(
            f"""
            import assert from "node:assert/strict";
            import {{
              dragOrigin,
              lockedViewportContent,
              panTo,
              pinchTransform,
              pinnedOverlayRect,
              zoomToward,
            }} from {MODULE!r};

            {body}

            console.log("ok");
            """
        ),
        encoding="utf-8",
    )
    result = subprocess.run([node, str(script)], check=False, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_second_drag_uses_current_offset_not_previous_origin(tmp_path: Path) -> None:
    """答题页曾写成 clientY - lightboxDragStart.y，第二次拖会跳到错误位置。"""
    run_node(
        tmp_path,
        """
        const firstOrigin = dragOrigin(100, 80, { x: 0, y: 0 });
        const offsetAfterMove = panTo(130, 120, firstOrigin);
        assert.deepEqual(offsetAfterMove, { x: 30, y: 40 });

        const secondOrigin = dragOrigin(130, 120, offsetAfterMove);
        assert.deepEqual(secondOrigin, { x: 100, y: 80 });

        const buggyY = 120 - firstOrigin.y;
        assert.notEqual(secondOrigin.y, buggyY);
        """,
    )


def test_pinch_keeps_the_image_point_under_the_fingers(tmp_path: Path) -> None:
    run_node(
        tmp_path,
        """
        const zoomed = pinchTransform({
          startScale: 1,
          startOffset: { x: 0, y: 0 },
          startMid: { x: 0, y: 0 },
          currentMid: { x: 0, y: 0 },
          startDistance: 100,
          currentDistance: 200,
        });
        assert.equal(zoomed.scale, 2);
        assert.deepEqual(zoomed.offset, { x: 0, y: 0 });

        const panned = pinchTransform({
          startScale: 1,
          startOffset: { x: 0, y: 0 },
          startMid: { x: 0, y: 0 },
          currentMid: { x: 40, y: -10 },
          startDistance: 100,
          currentDistance: 100,
        });
        assert.equal(panned.scale, 1);
        assert.deepEqual(panned.offset, { x: 40, y: -10 });
        """,
    )


def test_wheel_zoom_keeps_the_cursor_point_stable(tmp_path: Path) -> None:
    run_node(
        tmp_path,
        """
        const next = zoomToward({
          scale: 1,
          offset: { x: 0, y: 0 },
          nextScale: 2,
          focusX: 40,
          focusY: -20,
        });
        assert.equal(next.scale, 2);
        assert.deepEqual(next.offset, { x: -40, y: 20 });
        """,
    )


def test_zoomed_page_pins_overlay_to_visible_area(tmp_path: Path) -> None:
    """微信里整页被双指放大后，灯箱要钉在可见区，顶部「关闭」不能被挤出屏幕。"""
    run_node(
        tmp_path,
        """
        assert.equal(pinnedOverlayRect(null), null);
        const unzoomed = { scale: 1, offsetLeft: 0, offsetTop: 0, width: 375, height: 667 };
        assert.equal(pinnedOverlayRect(unzoomed), null);
        const zoomed = { scale: 2.5, offsetLeft: 120, offsetTop: 300, width: 150, height: 266.8 };
        assert.deepEqual(
          pinnedOverlayRect(zoomed),
          { left: 120, top: 300, width: 150, height: 266.8 },
        );
        """,
    )


def test_open_lightbox_locks_page_zoom_without_duplicating_viewport_keys(tmp_path: Path) -> None:
    run_node(
        tmp_path,
        """
        const base = "width=device-width, initial-scale=1, viewport-fit=cover";
        assert.equal(
          lockedViewportContent(base),
          base + ", maximum-scale=1, user-scalable=no",
        );
        assert.equal(
          lockedViewportContent("width=device-width, maximum-scale=5, user-scalable=yes"),
          "width=device-width, maximum-scale=1, user-scalable=no",
        );
        """,
    )
