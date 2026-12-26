#!/usr/bin/env python3
"""Send machine readings through the gateway and record every one that was accepted.

Prints a line every 5 seconds so you can see exactly when a drill hurts users.
check_loss.py later compares the accepted list with what Kafka really stored.
"""
import argparse
import http.client
import json
import pathlib
import random
import ssl
import threading
import time


def worker(index, args, context, stop_at, stats, lock, accepted):
    connection, seq, period = None, 0, args.workers / args.rate
    next_send = time.monotonic() + random.random() * period
    while time.monotonic() < stop_at:
        time.sleep(max(0, next_send - time.monotonic()))
        next_send = max(next_send + period, time.monotonic() - 1)
        seq += 1
        machine = f"excavator-{index:03d}"
        event_id = f"{args.run_id}-{machine}-{seq}"
        body = json.dumps({"event_id": event_id, "machine_id": machine,
                           "fuel_pct": round(random.uniform(5, 100), 1), "ts": time.time()})
        started, code = time.monotonic(), "error"
        try:
            if connection is None:
                if args.plain:
                    connection = http.client.HTTPConnection(args.host, args.port, timeout=10)
                else:
                    connection = http.client.HTTPSConnection(args.host, args.port, timeout=10,
                                                             context=context)
            connection.request("POST", "/v1/telemetry", body, {"Content-Type": "application/json"})
            response = connection.getresponse()
            response.read()
            code = response.status
        except (OSError, http.client.HTTPException):
            if connection:
                connection.close()
            connection = None
        with lock:
            stats.append((code, time.monotonic() - started))
            if code == 202:
                accepted.write(event_id + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--rate", type=float, default=50, help="requests per second")
    parser.add_argument("--workers", type=int, default=20)
    parser.add_argument("--duration", type=int, default=60, help="seconds")
    parser.add_argument("--run-id", default=time.strftime("run%m%d%H%M%S"))
    parser.add_argument("--ca", default="certs/tls.crt")
    parser.add_argument("--plain", action="store_true", help="HTTP, for tests")
    args = parser.parse_args()
    context = None if args.plain else ssl.create_default_context(cafile=args.ca)
    pathlib.Path("reports").mkdir(exist_ok=True)
    path, lock, stats = pathlib.Path(f"reports/{args.run_id}.accepted"), threading.Lock(), []
    total = {"sent": 0, "ok": 0}
    began, stop_at = time.monotonic(), time.monotonic() + args.duration
    print(f"run {args.run_id}: {args.rate:g} req/s for {args.duration}s", flush=True)
    with path.open("w") as accepted:
        threads = [threading.Thread(target=worker, args=(i, args, context, stop_at, stats, lock, accepted))
                   for i in range(args.workers)]
        for thread in threads:
            thread.start()
        while True:
            alive = any(t.is_alive() for t in threads)
            if alive:
                time.sleep(5)
            with lock:
                window, stats[:] = list(stats), []
            if window:
                ok = sum(code == 202 for code, _ in window)
                slow = sorted(t for _, t in window)[int(len(window) * .99)]
                bad = sorted({str(c) for c, _ in window if c != 202})
                total["sent"] += len(window)
                total["ok"] += ok
                print(f"{time.monotonic() - began:6.0f}s  sent {len(window):4d}  accepted {ok:4d}  "
                      f"failed {len(window) - ok:4d} {','.join(bad):12s} p99 {slow * 1000:6.0f} ms", flush=True)
            if not alive:
                break
    rate = 100 * total["ok"] / max(total["sent"], 1)
    print(f"\nsent {total['sent']}, accepted {total['ok']} ({rate:.2f}%)")
    print(f"next: python3 scripts/check_loss.py {args.run_id}")


if __name__ == "__main__":
    main()
