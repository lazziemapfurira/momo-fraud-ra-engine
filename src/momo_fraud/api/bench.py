"""Load-test a running scoring API with real transactions and report latency percentiles.

Start the API first (invoke api), then:
    python -m momo_fraud.api.bench --n 2000
Measures the full round trip (HTTP + JSON + scoring), which is what a payment switch sees.
"""

from __future__ import annotations

import argparse
import time
from datetime import datetime

import httpx
import numpy as np

from momo_fraud.db import get_engine
from momo_fraud.streaming.producer import to_message
from momo_fraud.streaming.replay import iter_events


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--start", default="2026-10-31")
    p.add_argument("--n", type=int, default=2000)
    a = p.parse_args()

    start = datetime.fromisoformat(a.start)
    payloads = []
    for kind, ev in iter_events(get_engine(), start, start.replace(hour=23, minute=59)):
        if kind == "txn":
            payloads.append(to_message(kind, ev)[1])
        if len(payloads) >= a.n:
            break
    lat, flagged = [], 0
    with httpx.Client(base_url=a.url, timeout=10) as client:
        for body in payloads:
            body = {k: v for k, v in body.items() if k != "type"}
            t0 = time.perf_counter()
            r = client.post("/score", json=body)
            lat.append((time.perf_counter() - t0) * 1000)
            r.raise_for_status()
            flagged += r.json()["decision"] != "allow"
    p50, p95, p99 = np.percentile(lat, [50, 95, 99])
    print(
        f"{len(lat)} requests: p50 {p50:.1f} ms, p95 {p95:.1f} ms, p99 {p99:.1f} ms; "
        f"{flagged} flagged"
    )


if __name__ == "__main__":
    main()
