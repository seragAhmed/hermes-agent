"""Anthropic ``ping`` keepalives count as stream activity for the stale-stream watchdog.

The SDK drops ``ping`` frames before yielding events, so a server that only sends keepalives
while it thinks or buffers tool input used to look silent and got its live connection killed.
Regression for #165723.
"""

import json

import anthropic
import httpx

from agent.anthropic_adapter import normalize_stream_usage


def _frame(event: str, data: dict) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()


def test_ping_keepalives_stamp_liveness_without_reaching_the_event_stream():
    liveness = {"t": 0.0}
    after_each_ping = []

    def body():
        yield _frame("message_start", {"type": "message_start", "message": {
            "id": "msg_1", "type": "message", "role": "assistant", "model": "test-model", "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 3, "output_tokens": 0}}})
        for _ in range(2):
            liveness["t"] = 0.0
            yield _frame("ping", {"type": "ping"})
            after_each_ping.append(liveness["t"])
        yield _frame("content_block_start", {"type": "content_block_start", "index": 0,
                                             "content_block": {"type": "text", "text": ""}})
        yield _frame("content_block_delta", {"type": "content_block_delta", "index": 0,
                                             "delta": {"type": "text_delta", "text": "ok"}})
        yield _frame("content_block_stop", {"type": "content_block_stop", "index": 0})
        yield _frame("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn"},
                                       "usage": {"output_tokens": 1}})
        yield _frame("message_stop", {"type": "message_stop"})

    transport = httpx.MockTransport(lambda request: httpx.Response(
        200, headers={"content-type": "text/event-stream"}, content=body(),
    ))
    with anthropic.Anthropic(
        api_key="dummy-key", base_url="https://example.invalid", max_retries=0,
        http_client=httpx.Client(transport=transport, trust_env=False),
    ) as client:
        with client.messages.stream(
            model="test-model", max_tokens=8, messages=[{"role": "user", "content": "hello"}],
        ) as stream:
            event_types = [event.type for event in normalize_stream_usage(stream, liveness=liveness)]
            final = stream.get_final_message()

    assert len(after_each_ping) == 2
    assert all(stamp > 0 for stamp in after_each_ping)
    assert "ping" not in event_types
    assert final.content[0].text == "ok"
