"""Measure the loopback app using a new local process and a fresh database."""

import argparse
from http.client import HTTPConnection
import json
from pathlib import Path
import math
import platform
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def get(port, route):
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    start = perf_counter()
    try:
        connection.request("GET", route)
        response = connection.getresponse()
        body = response.read()
        if response.status != 200:
            raise RuntimeError(f"Unexpected response {response.status} for {route}")
        return (perf_counter() - start) * 1000, len(body)
    finally:
        connection.close()


def rss_mib(pid):
    return int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(pid)]).strip()) / 1024


def measure(count):
    with TemporaryDirectory() as directory:
        start = perf_counter()
        with subprocess.Popen(
            [sys.executable, "-B", str(ROOT / "app.py"), "--port", "0", "--quiet",
             "--db", str(Path(directory) / "benchmark.sqlite3")], stdout=subprocess.PIPE, text=True,
        ) as app:
            try:
                line = app.stdout.readline().strip()
                port = urlsplit(line.removeprefix("Open ")).port
                if port is None:
                    raise RuntimeError("ATLAS did not start.")
                startup = (perf_counter() - start) * 1000
                peak = rss_mib(app.pid)
                results = {}
                routes = (
                    ("global_overview_html", "/"),
                    ("global_snapshot_json", "/api/world"),
                    ("global_analyst_json", "/api/world/analyst?q=What+significant+public+events+occurred+today%3F"),
                    ("global_scenario_catalog_json", "/api/world/models"),
                    ("location_briefing_json", "/api/locations/briefing?location=lisbon"),
                    ("location_analyst_json", "/api/locations/analyst?location=rotterdam&q=What+commercial+maritime+activity+was+reported%3F"),
                    ("source_health_v3_json", "/api/v3/source-health"),
                    ("workspace_html", "/?hours=384"),
                    ("case_json", "/api/case?hours=384"),
                    ("global_html", "/global?hours=24"),
                    ("investigation_json", "/api/investigate?hours=24&q=Why+800+lots%3F"),
                    ("simulation_lab_json", "/api/lab?hours=24"),
                )
                for label, route in routes:
                    for _ in range(10):
                        get(port, route)
                    samples = []
                    for index in range(count):
                        latency, size = get(port, route)
                        samples.append(latency)
                        if index % 25 == 0:
                            peak = max(peak, rss_mib(app.pid))
                    p95 = sorted(samples)[math.ceil(count * .95) - 1]
                    results[label] = dict(requests=count, p50_ms=round(median(samples), 3),
                                          p95_ms=round(p95, 3), response_bytes=size)
                return dict(platform=platform.platform(), python=platform.python_version(),
                            startup_ms=round(startup, 2), sampled_server_rss_mib=round(peak, 2),
                            routes=results)
            finally:
                app.terminate()
                app.wait(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=200)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be positive")
    print(json.dumps(measure(args.samples), indent=2))
