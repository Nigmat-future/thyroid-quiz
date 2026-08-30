from __future__ import annotations

import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

MODULE = (Path(__file__).parents[1] / "web" / "js" / "save_queue.js").as_uri()


def run_node(tmp_path: Path, body: str) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to exercise the browser save queue module")

    script = tmp_path / "save_queue_test.mjs"
    script.write_text(
        textwrap.dedent(
            f"""
            import assert from "node:assert/strict";
            import {{ createSaveQueue }} from {MODULE!r};

            // 可控时钟：把 setTimeout 换成手动推进，才能确定性地测防抖与退避。
            function makeClock() {{
              let now = 0;
              let seq = 0;
              const timers = new Map();
              return {{
                setTimer(fn, delay) {{
                  const id = ++seq;
                  timers.set(id, {{ fn, at: now + delay }});
                  return id;
                }},
                clearTimer(id) {{ timers.delete(id); }},
                pending() {{ return timers.size; }},
                async advance(ms) {{
                  const target = now + ms;
                  for (;;) {{
                    let next = null;
                    for (const [id, t] of timers) {{
                      if (t.at > target) continue;
                      if (next === null || t.at < timers.get(next).at) next = id;
                    }}
                    if (next === null) break;
                    const t = timers.get(next);
                    timers.delete(next);
                    now = t.at;
                    t.fn();
                    await flush();
                  }}
                  now = target;
                  await flush();
                }},
              }};
            }}

            const flush = () => new Promise((r) => setImmediate(r));
            const deferred = () => {{
              let resolve, reject;
              const promise = new Promise((res, rej) => {{ resolve = res; reject = rej; }});
              return {{ promise, resolve, reject }};
            }};

            {body}

            console.log("ok");
            """
        ),
        encoding="utf-8",
    )
    result = subprocess.run([node, str(script)], check=False, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_in_flight_flush_is_coalesced_instead_of_duplicated(tmp_path: Path) -> None:
    """生产日志实测每个答案被 PUT 1.84 次：防抖保存在途时翻页又发了同一份。"""
    run_node(
        tmp_path,
        """
        const clock = makeClock();
        const sent = [];
        let gate = deferred();
        let dirty = [{ question_id: 1, answer_text: "A" }];

        const queue = createSaveQueue({
          collect: () => ({ items: dirty, revs: new Map([[1, 1]]) }),
          send: (items) => { sent.push(items); return gate.promise; },
          commit: () => { dirty = []; },
          setTimer: clock.setTimer,
          clearTimer: clock.clearTimer,
          debounceMs: 600,
        });

        queue.schedule();
        await clock.advance(600);            // 防抖到期 -> 第一份 PUT 上路
        assert.equal(sent.length, 1, "debounce should fire exactly one request");

        queue.flushNow();                    // 翻页：回执还没回来
        queue.flushNow();
        await flush();
        assert.equal(sent.length, 1, "in-flight flush must not duplicate the request");

        gate.resolve({ answers: [] });
        await flush();
        await flush();
        assert.equal(sent.length, 1, "nothing left dirty -> no extra round");
        """,
    )


def test_edits_during_flight_are_sent_in_a_second_round(tmp_path: Path) -> None:
    run_node(
        tmp_path,
        """
        const clock = makeClock();
        const sent = [];
        const gates = [deferred(), deferred()];
        let dirty = [{ question_id: 1, answer_text: "A" }];

        const queue = createSaveQueue({
          collect: () => ({ items: dirty, revs: new Map() }),
          send: (items) => {
            sent.push(items.map((i) => i.answer_text));
            return gates[sent.length - 1].promise;
          },
          commit: () => {},
          setTimer: clock.setTimer,
          clearTimer: clock.clearTimer,
        });

        queue.flushNow();
        await flush();
        assert.deepEqual(sent, [["A"]]);

        dirty = [{ question_id: 2, answer_text: "B" }];   // 在途期间又改了
        queue.flushNow();
        gates[0].resolve({ answers: [] });
        await flush(); await flush(); await flush();

        assert.deepEqual(sent, [["A"], ["B"]], "second round must pick up the new edit");
        gates[1].resolve({ answers: [] });
        """,
    )


def test_failure_retries_with_exponential_backoff(tmp_path: Path) -> None:
    run_node(
        tmp_path,
        """
        const clock = makeClock();
        const states = [];
        let attempts = 0;
        let dirty = [{ question_id: 1, answer_text: "A" }];

        const queue = createSaveQueue({
          collect: () => ({ items: dirty, revs: new Map() }),
          send: async () => {
            attempts += 1;
            if (attempts < 3) throw new Error("network down");
            return { answers: [] };
          },
          commit: () => { dirty = []; },
          onState: (s, d) => states.push(d === undefined ? s : `${s}:${d}`),
          setTimer: clock.setTimer,
          clearTimer: clock.clearTimer,
          retryBaseMs: 1000,
          retryMaxMs: 15000,
        });

        queue.flushNow();
        await flush();
        assert.equal(attempts, 1);
        assert.ok(states.includes("retrying:1000"), states.join(","));

        await clock.advance(1000);
        assert.equal(attempts, 2);
        assert.ok(states.includes("retrying:2000"), "backoff must double: " + states.join(","));

        await clock.advance(2000);
        assert.equal(attempts, 3, "third try succeeds");
        assert.equal(states[states.length - 1], "saved");
        assert.equal(dirty.length, 0, "queue drained after the successful retry");

        // 成功一次之后退避必须归零，否则下一次偶发失败会直接等 4 秒起步。
        states.length = 0;
        dirty = [{ question_id: 2, answer_text: "B" }];
        attempts = -1;            // 让下一次 send 再失败一回
        queue.flushNow();
        await flush();
        assert.ok(
          states.includes("retrying:1000"),
          "backoff must reset to base after a success, got: " + states.join(","),
        );
        """,
    )


def test_debounce_does_not_pile_on_while_a_retry_is_armed(tmp_path: Path) -> None:
    """断网期间继续答题不该每 600ms 再打一次；退避重试会带上全部脏数据。"""
    run_node(
        tmp_path,
        """
        const clock = makeClock();
        const states = [];
        let attempts = 0;

        const queue = createSaveQueue({
          collect: () => ({ items: [{ question_id: 1 }], revs: new Map() }),
          send: async () => { attempts += 1; throw new Error("network down"); },
          commit: () => {},
          onState: (s, d) => states.push(d === undefined ? s : `${s}:${d}`),
          setTimer: clock.setTimer,
          clearTimer: clock.clearTimer,
          debounceMs: 600,
          retryBaseMs: 5000,
        });

        queue.flushNow();
        await flush();
        assert.equal(attempts, 1);

        queue.schedule();          // 医生继续答题
        queue.schedule();
        await clock.advance(600);
        assert.equal(attempts, 1, "debounce must not fire while a retry is pending");
        assert.equal(
          states[states.length - 1], "retrying:5000",
          "the retry hint must survive: " + states.join(","),
        );

        await clock.advance(4400);
        assert.equal(attempts, 2, "the armed retry still fires");
        """,
    )


def test_non_retryable_error_stops_the_backoff_loop(tmp_path: Path) -> None:
    """401 交给重新登录流程、409 已提交 —— 都不该继续退避重试。"""
    run_node(
        tmp_path,
        """
        const clock = makeClock();
        let attempts = 0;

        const queue = createSaveQueue({
          collect: () => ({ items: [{ question_id: 1 }], revs: new Map() }),
          send: async () => {
            attempts += 1;
            const error = new Error("unauthorized");
            error.status = 401;
            throw error;
          },
          commit: () => {},
          onError: (error) => error.status !== 401,
          setTimer: clock.setTimer,
          clearTimer: clock.clearTimer,
        });

        queue.flushNow();
        await flush();
        assert.equal(attempts, 1);
        assert.equal(clock.pending(), 0, "no retry timer should be armed for a 401");

        await clock.advance(60000);
        assert.equal(attempts, 1, "401 must not be retried on a timer");
        """,
    )


def test_offline_holds_the_batch_without_sending(tmp_path: Path) -> None:
    run_node(
        tmp_path,
        """
        const clock = makeClock();
        const states = [];
        let offline = true;
        let attempts = 0;

        const queue = createSaveQueue({
          collect: () => ({ items: [{ question_id: 1 }], revs: new Map() }),
          send: async () => { attempts += 1; return { answers: [] }; },
          commit: () => {},
          isOffline: () => offline,
          onState: (s) => states.push(s),
          setTimer: clock.setTimer,
          clearTimer: clock.clearTimer,
        });

        assert.equal(await queue.flushNow(), false);
        assert.equal(attempts, 0, "offline must not hit the network");
        assert.ok(states.includes("offline"));

        offline = false;
        await queue.flushNow();
        assert.equal(attempts, 1, "coming back online sends the held batch");
        """,
    )


def test_stop_disarms_every_timer(tmp_path: Path) -> None:
    run_node(
        tmp_path,
        """
        const clock = makeClock();
        let attempts = 0;

        const queue = createSaveQueue({
          collect: () => ({ items: [{ question_id: 1 }], revs: new Map() }),
          send: async () => { attempts += 1; throw new Error("boom"); },
          commit: () => {},
          setTimer: clock.setTimer,
          clearTimer: clock.clearTimer,
        });

        queue.schedule();
        queue.stop();
        await clock.advance(60000);
        assert.equal(attempts, 0, "a stopped queue must not fire pending work");
        assert.equal(await queue.flushNow(), false);
        assert.equal(attempts, 0);
        """,
    )
