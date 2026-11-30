"""Measure loopback pilot API latency using synthetic traffic and a pilot user's JWT."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request
from uuid import uuid4


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=["positions", "upload"])
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--workers", type=int, choices=range(1, 11), default=1)
    parser.add_argument("--requests", type=int, default=10)
    args = parser.parse_args()
    token = os.getenv("PILOT_JWT")
    if not token or not 1 <= args.requests <= 200 or not 1 <= args.port <= 65535:
        parser.error("Set PILOT_JWT, a valid port, and 1 to 200 requests.")
    batch = uuid4().hex
    base = f"http://127.0.0.1:{args.port}/api/v1"

    def measure(index):
        opener = build_opener(ProxyHandler({}), NoRedirect())
        headers = {"Authorization": "Bearer " + token}
        path = "/recruitment/positions"
        body = None
        if args.scenario == "upload":
            path = "/knowledge/upload"
            name = f"pilot-{batch}-{index}.md"
            headers["Content-Type"] = f"multipart/form-data; boundary={batch}"
            body = (f'--{batch}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                    f'Content-Type: text/markdown\r\n\r\nSynthetic pilot document {index}.\r\n--{batch}--\r\n').encode()
        started = perf_counter()
        try:
            with opener.open(Request(base + path, body, headers), timeout=30) as response:
                json.load(response)
                status = str(response.status)
        except HTTPError as error:
            status = str(error.code)
        except (URLError, OSError, ValueError) as error:
            status = type(error).__name__
        return status, (perf_counter() - started) * 1000

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(measure, range(args.requests)))
    times = sorted(ms for _, ms in results)
    counts = {}
    for status, _ in results:
        counts[status] = counts.get(status, 0) + 1
    failed = sum(count for status, count in counts.items() if not status.startswith("2"))
    print(json.dumps(dict(scenario=args.scenario, batch=batch, workers=args.workers,
                          requests=args.requests, statuses=counts, errorRate=failed / args.requests,
                          p50Ms=round(times[math.ceil(.5 * len(times)) - 1], 2),
                          p95Ms=round(times[math.ceil(.95 * len(times)) - 1], 2))))
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
