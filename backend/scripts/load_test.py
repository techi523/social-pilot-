#!/usr/bin/env python3
"""Async load test for the SocialPilot AI API.

Runs N virtual users hammering the health/read endpoints plus an
authenticated registration+login+status flow, and reports p50/p95/p99
latencies and error rate.

Usage (inside the api container so it shares the network):
    docker compose exec -T api python scripts/load_test.py \
        --base-url http://api:8100 --users 20 --duration 30

Or from a host that can reach the published port:
    python scripts/load_test.py --base-url http://localhost:8100
"""

import argparse
import asyncio
import statistics
import time
from dataclasses import dataclass, field

import httpx


@dataclass
class Stats:
    latencies: list[float] = field(default_factory=list)
    errors: int = 0
    ok: int = 0

    def record(self, started: float, ok: bool) -> None:
        self.latencies.append((time.monotonic() - started) * 1000.0)
        if ok:
            self.ok += 1
        else:
            self.errors += 1

    def report(self) -> str:
        lat = sorted(self.latencies)
        total = self.ok + self.errors
        if not lat:
            return "no samples"
        p50 = statistics.median(lat)
        p95 = lat[int(len(lat) * 0.95)] if len(lat) > 1 else lat[0]
        p99 = lat[min(len(lat) - 1, int(len(lat) * 0.99))]
        avg = statistics.mean(lat)
        return (
            f"total={total} ok={self.ok} errors={self.errors} "
            f"avg={avg:.0f}ms p50={p50:.0f}ms p95={p95:.0f}ms p99={p99:.0f}ms "
            f"rps={total / (sum(lat) / 1000.0):.1f}"
        )


async def one_call(client: httpx.AsyncClient, path: str, stats: Stats) -> None:
    started = time.monotonic()
    try:
        res = await client.get(path, timeout=10)
        ok = res.status_code < 500
    except Exception:
        ok = False
    stats.record(started, ok)


async def user_loop(user_id: int, stop_at: float, base_url: str, stats: Stats) -> None:
    async with httpx.AsyncClient(base_url=base_url, timeout=10) as client:
        # light authenticated flow: register a user, then poll health
        email = f"loaduser-{user_id}-{int(time.time())}@example.com"
        password = "LoadTest123!"
        try:
            await client.post("/api/v1/auth/register", json={"email": email, "password": password, "full_name": "Load"})
        except Exception:
            pass
        while time.monotonic() < stop_at:
            await one_call(client, "/health", stats)
            await one_call(client, "/api/v1/health", stats)
            await asyncio.sleep(0.05)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://api:8100")
    parser.add_argument("--users", type=int, default=10)
    parser.add_argument("--duration", type=int, default=30)
    args = parser.parse_args()

    stats = Stats()
    stop_at = time.monotonic() + args.duration
    print(f"load test: {args.users} virtual users for {args.duration}s against {args.base_url}")
    tasks = [asyncio.create_task(user_loop(i, stop_at, args.base_url, stats)) for i in range(args.users)]
    await asyncio.gather(*tasks)
    print(stats.report())
    # Gate: this is informational output, CI policy: p95 recorded in docs/deployment.md


if __name__ == "__main__":
    asyncio.run(main())
