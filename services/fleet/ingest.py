"""HTTP front door: validate a machine reading, write it to Kafka, then answer 202.

The 202 is a promise. It is only sent after Kafka confirms the write (acks=all),
so an accepted reading survives the loss of one broker.
"""
import json
import logging
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from prometheus_client import Counter, Histogram, start_http_server

from fleet.common import TOPIC, kafka_config

log = logging.getLogger("ingest")
REQUESTS = Counter("ingest_requests_total", "Telemetry requests", ["code"])
LATENCY = Histogram("ingest_request_seconds", "Request time including the Kafka write",
                    buckets=(.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5, 10))
MAX_BODY = 16 * 1024
DELIVERY_TIMEOUT = 8.0


def validate(event):
    """Return an error message, or None when the reading is usable."""
    if not isinstance(event, dict):
        return "body must be a JSON object"
    for field in ("event_id", "machine_id"):
        value = event.get(field)
        if not isinstance(value, str) or not 0 < len(value) <= 128:
            return f"{field} must be a non-empty string"
    fuel = event.get("fuel_pct")
    if isinstance(fuel, bool) or not isinstance(fuel, (int, float)) or not 0 <= fuel <= 100:
        return "fuel_pct must be a number from 0 to 100"
    return None


class Publisher:
    def __init__(self, producer):
        self.producer = producer
        threading.Thread(target=self._poll, daemon=True).start()

    def _poll(self):
        while True:
            self.producer.poll(0.05)

    def publish(self, event):
        """Block until Kafka confirms the write. Returns True on success."""
        done, result = threading.Event(), {}

        def on_delivery(err, _msg):
            result["err"] = err
            done.set()

        try:
            # Keyed by machine, so one machine's readings stay in order.
            self.producer.produce(TOPIC, key=event["machine_id"],
                                  value=json.dumps(event), on_delivery=on_delivery)
        except BufferError:
            return False
        return done.wait(DELIVERY_TIMEOUT) and result["err"] is None


def make_handler(publisher, state):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 60

        def _reply(self, code, payload, count=False):
            body = json.dumps(payload).encode()
            if count:
                REQUESTS.labels(str(code)).inc()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            if state["draining"]:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/healthz":
                self._reply(200, {"status": "ok"})
            elif self.path == "/readyz":
                ready = not state["draining"]
                self._reply(200 if ready else 503, {"ready": ready})
            else:
                self._reply(404, {"error": "not found"})

        def do_POST(self):
            started = time.monotonic()
            try:
                length = int(self.headers.get("Content-Length", 0))
            except ValueError:
                length = -1
            if not 0 < length <= MAX_BODY:
                self.close_connection = True   # the body was not read
                return self._reply(413 if length > MAX_BODY else 400,
                                   {"error": "body missing or too large"}, count=True)
            raw = self.rfile.read(length)
            if self.path != "/v1/telemetry":
                return self._reply(404, {"error": "not found"}, count=True)
            try:
                event = json.loads(raw)
            except ValueError:
                return self._reply(400, {"error": "invalid JSON"}, count=True)
            error = validate(event)
            if error:
                return self._reply(400, {"error": error}, count=True)
            ok = publisher.publish(event)
            LATENCY.observe(time.monotonic() - started)
            if ok:
                self._reply(202, {"accepted": event["event_id"]}, count=True)
            else:
                self._reply(503, {"error": "not stored, retry"}, count=True)

        def log_message(self, *_args):
            pass   # metrics cover traffic; per-request logs would drown real errors

    return Handler


class Server(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True


def main():
    from confluent_kafka import Producer
    logging.basicConfig(level=logging.INFO)
    producer = Producer(kafka_config(**{
        "acks": "all",
        "enable.idempotence": True,
        "linger.ms": 5,
        "delivery.timeout.ms": 7000,
        "request.timeout.ms": 3000,
        "client.id": "ingest",
    }), logger=log)
    state = {"draining": False}
    server = Server(("", 8080), make_handler(Publisher(producer), state))
    start_http_server(9090)

    def stop(*_):
        def drain():
            # Fail readiness first, give Envoy time to notice, then stop.
            state["draining"] = True
            time.sleep(10)
            server.shutdown()
        threading.Thread(target=drain).start()

    signal.signal(signal.SIGTERM, stop)
    log.info("ingest listening on :8080")
    server.serve_forever()
    producer.flush(10)


if __name__ == "__main__":
    main()
