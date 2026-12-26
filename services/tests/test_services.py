import http.client
import json
import threading

import pytest

from fleet.ingest import Publisher, Server, make_handler, validate
from fleet.state import FleetState

GOOD = {"event_id": "r1-m1-1", "machine_id": "m1", "fuel_pct": 42.5}


class FakeProducer:
    def __init__(self, error=None):
        self.error, self.sent, self.pending = error, [], []

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, key, json.loads(value)))
        self.pending.append(on_delivery)

    def poll(self, _timeout):
        threading.Event().wait(0.005)
        while self.pending:
            self.pending.pop()(self.error, None)


@pytest.fixture
def serve():
    servers = []

    def start(error=None):
        producer, state = FakeProducer(error), {"draining": False}
        server = Server(("127.0.0.1", 0), make_handler(Publisher(producer), state))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return server.server_port, producer, state
    yield start
    for server in servers:
        server.shutdown()


def call(port, method, path, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(method, path, body=body)
    response = conn.getresponse()
    return response.status, json.loads(response.read())


def test_accepts_only_after_kafka_confirms(serve):
    port, producer, _ = serve()
    assert call(port, "POST", "/v1/telemetry", json.dumps(GOOD)) == (202, {"accepted": "r1-m1-1"})
    assert producer.sent == [("telemetry", "m1", GOOD)]


def test_returns_503_when_kafka_rejects(serve):
    port, _, _ = serve(error="not enough replicas")
    assert call(port, "POST", "/v1/telemetry", json.dumps(GOOD))[0] == 503


@pytest.mark.parametrize("body", ["{", "[]", "{}", json.dumps({**GOOD, "fuel_pct": 101}),
                                  json.dumps({**GOOD, "machine_id": ""})])
def test_rejects_bad_input_without_touching_kafka(serve, body):
    port, producer, _ = serve()
    assert call(port, "POST", "/v1/telemetry", body)[0] == 400
    assert producer.sent == []


def test_readiness_fails_while_draining_but_liveness_does_not(serve):
    port, _, state = serve()
    assert call(port, "GET", "/readyz")[0] == 200
    state["draining"] = True
    assert call(port, "GET", "/readyz")[0] == 503
    assert call(port, "GET", "/healthz")[0] == 200


def test_validate():
    assert validate(GOOD) is None
    assert "fuel_pct" in validate({**GOOD, "fuel_pct": True})


def test_state_dedupes_and_survives_garbage():
    state = FleetState(remember=2)
    raw = json.dumps(GOOD).encode()
    assert [state.apply(raw), state.apply(raw), state.apply(b"nope")] == [
        "processed", "duplicate", "invalid"]
    for i in range(5):
        state.apply(json.dumps({**GOOD, "event_id": str(i)}).encode())
    assert len(state.seen) == 2
