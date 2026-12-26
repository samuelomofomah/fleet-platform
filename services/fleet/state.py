"""Consumer: keeps the latest reading per machine and drops duplicates.

Offsets are committed after processing, so a crash replays readings instead of
losing them. Replays and gateway retries are harmless because of the dedupe.
"""
import json
import logging
import signal
from collections import OrderedDict

from prometheus_client import Counter, Gauge, start_http_server

from fleet.common import TOPIC, kafka_config

log = logging.getLogger("fleet-state")
PROCESSED = Counter("fleet_events_processed_total", "Readings applied")
DUPLICATES = Counter("fleet_events_duplicate_total", "Readings seen before and skipped")
BAD = Counter("fleet_events_invalid_total", "Messages that could not be parsed")
MACHINES = Gauge("fleet_machines_known", "Machines with a current state")
LOW_FUEL = Gauge("fleet_machines_low_fuel", "Machines under 15 percent fuel")


class FleetState:
    def __init__(self, remember=50_000):
        self.latest = {}
        self.seen = OrderedDict()
        self.remember = remember

    def apply(self, raw):
        """Returns 'processed', 'duplicate' or 'invalid'."""
        try:
            event = json.loads(raw)
            event_id, machine, fuel = event["event_id"], event["machine_id"], event["fuel_pct"]
        except (ValueError, KeyError, TypeError):
            return "invalid"
        if event_id in self.seen:
            return "duplicate"
        self.seen[event_id] = True
        if len(self.seen) > self.remember:
            self.seen.popitem(last=False)
        self.latest[machine] = fuel
        return "processed"


def main():
    from confluent_kafka import Consumer
    logging.basicConfig(level=logging.INFO)
    running = {"on": True}
    signal.signal(signal.SIGTERM, lambda *_: running.update(on=False))
    consumer = Consumer(kafka_config(**{
        "group.id": "fleet-state",
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
        "partition.assignment.strategy": "cooperative-sticky",
    }), logger=log)
    consumer.subscribe([TOPIC])
    start_http_server(9090)
    state = FleetState()
    counters = {"processed": PROCESSED, "duplicate": DUPLICATES, "invalid": BAD}
    log.info("consuming %s", TOPIC)
    try:
        while running["on"]:
            messages = consumer.consume(num_messages=200, timeout=1.0)
            good = False
            for message in messages:
                if message.error():
                    log.warning("kafka: %s", message.error())
                    continue
                counters[state.apply(message.value())].inc()
                good = True
            if good:
                MACHINES.set(len(state.latest))
                LOW_FUEL.set(sum(f < 15 for f in state.latest.values()))
                consumer.commit(asynchronous=True)
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
