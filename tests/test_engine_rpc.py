"""Offline tests for the JSON-RPC line framing of the engine (octapro.engine.rpc)."""

import io
import json

import pytest

from octapro.engine import rpc


class EchoEngine:
    """Minimal engine: `echo` returns its params, `boom` raises, `stop` requests shutdown."""

    def __init__(self):
        self.stop_requested = False

    def call(self, method, params):
        if method == "echo":
            return params
        if method == "needs_int":
            if not isinstance(params.get("n"), int):
                raise rpc.RpcError(rpc.INVALID_PARAMS, "INVALID_PARAMS", {"field": "n"})
            return {"n": params["n"]}
        if method == "stop":
            self.stop_requested = True
            return {}
        raise rpc.RpcError(rpc.METHOD_NOT_FOUND, "METHOD_NOT_FOUND", {"method": method})


def run(lines: str, engine=None):
    out = io.StringIO()
    writer = rpc.MessageWriter(out)
    rpc.serve(io.StringIO(lines), writer, engine or EchoEngine())
    return [json.loads(x) for x in out.getvalue().splitlines()], out.getvalue()


def req(i, method, params=None):
    return json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params or {}}) + "\n"


def test_reply_pairs_with_id_and_is_compact():
    msgs, raw = run(req(1, "echo", {"a": 1}))
    assert msgs == [{"jsonrpc": "2.0", "id": 1, "result": {"a": 1}}]
    assert raw == '{"jsonrpc":"2.0","id":1,"result":{"a":1}}\n'


def test_one_reply_per_request_in_order():
    msgs, _ = run(req(1, "echo") + req(2, "echo") + req(3, "echo"))
    assert [m["id"] for m in msgs] == [1, 2, 3]


def test_parse_error_has_null_id_and_engine_keeps_running():
    msgs, _ = run("not json\n" + req(2, "echo"))
    assert msgs[0]["id"] is None and msgs[0]["error"]["code"] == -32700
    assert msgs[0]["error"]["message"] == "PARSE_ERROR"
    assert msgs[1]["result"] == {}


@pytest.mark.parametrize(
    "line",
    [
        '[1,2,3]\n',
        '{"id":1,"method":"echo","params":{}}\n',  # no jsonrpc
        '{"jsonrpc":"1.0","id":1,"method":"echo","params":{}}\n',
        '{"jsonrpc":"2.0","id":1,"params":{}}\n',  # no method
        '{"jsonrpc":"2.0","id":1,"method":5,"params":{}}\n',
        '{"jsonrpc":"2.0","id":1,"method":"echo","params":[1]}\n',  # params not an object
        '{"jsonrpc":"2.0","id":"x","method":"echo","params":{}}\n',  # id not an integer
        '{"jsonrpc":"2.0","id":0,"method":"echo","params":{}}\n',  # id not positive
        '{"jsonrpc":"2.0","id":true,"method":"echo","params":{}}\n',
    ],
)
def test_invalid_request(line):
    msgs, _ = run(line)
    assert len(msgs) == 1
    assert msgs[0]["error"]["code"] == -32600
    assert msgs[0]["error"]["message"] == "INVALID_REQUEST"


def test_invalid_request_keeps_valid_id():
    msgs, _ = run('{"jsonrpc":"2.0","id":7,"params":{}}\n')
    assert msgs[0]["id"] == 7


def test_missing_params_defaults_to_empty_object():
    msgs, _ = run('{"jsonrpc":"2.0","id":1,"method":"echo"}\n')
    assert msgs[0]["result"] == {}


def test_unknown_method():
    msgs, _ = run(req(1, "nope"))
    assert msgs[0]["error"]["code"] == -32601


def test_bad_params_carry_field():
    msgs, _ = run(req(1, "needs_int", {"n": "x"}))
    assert msgs[0]["error"]["code"] == -32602
    assert msgs[0]["error"]["data"] == {"field": "n"}


def test_over_long_line_is_rejected_and_discarded():
    big = '{"jsonrpc":"2.0","id":1,"method":"echo","params":{"x":"' + "a" * 70000 + '"}}\n'
    msgs, _ = run(big + req(2, "echo"))
    assert msgs[0]["error"]["code"] == -32600
    assert msgs[0]["id"] is None
    assert msgs[1]["id"] == 2 and msgs[1]["result"] == {}
    assert len(msgs) == 2


def test_events_have_no_id():
    out = io.StringIO()
    w = rpc.MessageWriter(out)
    w.send_event("event.connection", {"state": "connected", "transport": "fake"})
    msg = json.loads(out.getvalue())
    assert "id" not in msg and msg["method"] == "event.connection"
    assert msg["params"]["state"] == "connected"


def test_eof_is_a_clean_exit():
    msgs, _ = run("")
    assert msgs == []


def test_stop_request_ends_loop_after_reply():
    msgs, _ = run(req(1, "stop") + req(2, "echo"))
    assert [m["id"] for m in msgs] == [1]


def test_blank_lines_ignored():
    msgs, _ = run("\n\n" + req(1, "echo"))
    assert len(msgs) == 1


def test_only_messages_on_output():
    _, raw = run(req(1, "echo") + "garbage\n")
    for line in raw.splitlines():
        assert json.loads(line)["jsonrpc"] == "2.0"
