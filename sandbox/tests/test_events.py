import asyncio
import json

from worker.events import EventBuffer, format_sse


async def collect(buf, n, after=0):
    out = []
    async for e in buf.stream(after, keepalive=5):
        if e is not None:
            out.append(e)
            if len(out) == n:
                return out


async def test_ids_incremental_without_gaps():
    buf = EventBuffer("ws")
    for i in range(5):
        e = await buf.publish("assistant_text", {"i": i})
        assert e["id"] == i + 1
        assert e["workspace_id"] == "ws"
    assert [e["id"] for e in await collect(buf, 5)] == [1, 2, 3, 4, 5]


def test_format_sse():
    buf = EventBuffer("ws")
    e = asyncio.run(buf.publish("agent_started", {"prompt": "hi"}, run_id="r1"))
    frame = format_sse(e)
    lines = frame.split("\n")
    assert lines[0] == "id: 1"
    assert lines[1] == "event: agent_started"
    assert json.loads(lines[2].removeprefix("data: ")) == e
    assert frame.endswith("\n\n")


async def test_resume_after_id():
    buf = EventBuffer("ws")
    for _ in range(4):
        await buf.publish("assistant_text")
    assert [e["id"] for e in await collect(buf, 2, after=2)] == [3, 4]


async def test_bounded_buffer_drops_oldest():
    buf = EventBuffer("ws", size=3)
    for _ in range(5):
        await buf.publish("assistant_text")
    assert [e["id"] for e in await collect(buf, 3)] == [3, 4, 5]
    assert [e["id"] for e in await collect(buf, 3, after=0)] == [3, 4, 5]


async def test_two_consumers_same_sequence_and_close_is_isolated():
    buf = EventBuffer("ws")
    a = asyncio.create_task(collect(buf, 3))
    b_gen = buf.stream(0, keepalive=5)
    await asyncio.sleep(0)
    await buf.publish("assistant_text")
    first = await anext(b_gen)
    await b_gen.aclose()  # consumer b disconnects
    await buf.publish("assistant_text")
    await buf.publish("assistant_text")
    got = await asyncio.wait_for(a, 2)
    assert [e["id"] for e in got] == [1, 2, 3]
    assert first["id"] == 1


async def test_keepalive_tick():
    buf = EventBuffer("ws")
    async for e in buf.stream(0, keepalive=0.05):
        assert e is None
        break


async def test_redaction():
    buf = EventBuffer("ws", secrets=("supersecretvalue",))
    e = await buf.publish("assistant_text", {"text": "key=supersecretvalue"})
    assert "supersecretvalue" not in json.dumps(e)
