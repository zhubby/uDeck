#!/usr/bin/env python3
"""Measure repeatable local performance paths without QML rendering.

The matrix is intentionally independent of a compositor, D-Bus services and
user data. Its JSON output can be copied to the arm64 device and rerun with
the same command for a comparable baseline.
"""

import argparse
import functools
import json
import math
import os
import platform
import statistics
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from udeck.apps.common.controller import AppController
from udeck.apps.common.library import Source, scan
from udeck.apps.common.model import CardListModel
from udeck.files import FileOperations, query_entries
from udeck.runtime_console.processes import partition, read_snapshot


def measure(function, samples):
    values = []
    for _ in range(samples):
        started = time.perf_counter()
        function()
        values.append((time.perf_counter() - started) * 1000)
    ordered = sorted(values)
    return {"samples": samples, "medianMs": round(statistics.median(values), 3),
            "p95Ms": round(ordered[math.ceil(samples * .95) - 1], 3),
            "minMs": round(ordered[0], 3), "maxMs": round(ordered[-1], 3)}


def add_result(results, name, scale, measurement, **extra):
    results.append({"name": name, "scale": scale, **measurement, **extra})


def create_proc_fixture(root, count):
    """Create a deterministic /proc-shaped tree for console sampling."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "stat").write_text("cpu 100 200 300 400 500 600 700 800\n")
    (root / "meminfo").write_text("MemTotal:       2048000 kB\nMemAvailable:   1024000 kB\n")
    (root / "uptime").write_text("1234.5 12.0\n")
    for index in range(count):
        pid = 1000 + index
        parent = 1 if index == 0 else 1000
        fields = ["S"] + ["0"] * 21
        fields[1] = str(parent)
        fields[11], fields[12], fields[19], fields[21] = "10", "20", "100", "2"
        directory = root / str(pid)
        directory.mkdir()
        (directory / "stat").write_text(f"{pid} (udeck-bench-{pid}) {' '.join(fields)}\n")


def benchmark_runtime_console(root, count, samples):
    """Measure synthetic /proc enumeration and process-tree partitioning."""
    proc = root / f"proc-{count}"
    create_proc_fixture(proc, count)
    snapshot = read_snapshot(proc, ticks_per_second=100, page_size=4096)
    roots = {"udeck": snapshot.processes[1000].identity}
    sampling = measure(functools.partial(read_snapshot, proc, ticks_per_second=100, page_size=4096), samples)
    partitioning = measure(functools.partial(partition, snapshot, roots), samples)
    return sampling, partitioning


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=7)
    parser.add_argument("--scales", nargs="+", type=int, default=[100, 1000, 3000])
    parser.add_argument("--output", type=Path)
    options = parser.parse_args()
    if options.samples < 3 or any(scale < 1 for scale in options.scales):
        parser.error("samples must be at least 3 and scales must be positive")

    application = QCoreApplication.instance() or QCoreApplication([])
    results = []
    with tempfile.TemporaryDirectory(prefix="udeck-perf-matrix-") as directory:
        root = Path(directory)

        for scale in options.scales:
            scan_root = root / f"scan-{scale}"
            scan_root.mkdir()
            for index in range(scale):
                (scan_root / f"book-{index:06}.txt").write_bytes(b"uDeck benchmark\n" * 8)
            source = Source.create(scan_root)
            cold = measure(functools.partial(scan, source, "reader", metadata=False, cache={}), options.samples)
            cached_rows = scan(source, "reader", metadata=False, cache={})
            cache = {row["path"]: row for row in cached_rows}
            hot = measure(functools.partial(scan, source, "reader", metadata=False, cache=cache), options.samples)
            add_result(results, "library.scan.cold", scale, cold, app="reader")
            add_result(results, "library.scan.hot", scale, hot, app="reader")

            files_root = root / f"files-{scale}"
            files_root.mkdir()
            for index in range(scale):
                (files_root / f"file-{index:06}.txt").write_bytes(b"x" * 32)
            operations = FileOperations()
            listing = measure(functools.partial(operations.list_directory, files_root), options.samples)
            add_result(results, "files.list_directory", scale, listing)

            sampling, partitioning = benchmark_runtime_console(root, scale, options.samples)
            add_result(results, "runtime_console.read_snapshot", scale, sampling)
            add_result(results, "runtime_console.partition", scale, partitioning)

        for scale in (10000, 100000):
            entries = [{"id": str(index), "name": f"file-{index:06}.txt",
                        "directory": index % 10 == 0, "kind": "text", "size": index,
                        "modified": index} for index in range(scale)]
            query = measure(functools.partial(query_entries, entries, sort="name"), options.samples)
            add_result(results, "files.query_entries.name", scale, query)

        controller = AppController("reader", root / "controller", root / "settings.json")
        try:
            for scale in (1000, 10000, 20000):
                controller.library.items = [{
                    "id": str(index), "sourceId": "synthetic-books", "title": f"Book {index}",
                    "format": "PDF", "folder": "/Books", "path": f"/Books/{index}.pdf",
                    "stamp": [1024, index], "cover": "", "artist": "", "album": "",
                    "metadata": {},
                } for index in range(scale)]
                controller.publish()
                full = measure(lambda: controller.snapshot(compact=False), options.samples)
                compact = measure(lambda: controller.snapshot(compact=True), options.samples)
                add_result(results, "controller.snapshot.full", scale, full)
                add_result(results, "controller.snapshot.compact", scale, compact)
            unchanged_poll = measure(controller.poll, options.samples * 10)
            add_result(results, "controller.poll.unchanged_config", 20000, unchanged_poll)
        finally:
            controller.close()

        model = CardListModel()
        model.set_entries([{"id": str(index), "title": f"Card {index}"} for index in range(10000)], "en")
        role = model.entry_role
        index = model.index(5000, 0)
        cold = measure(lambda: (model._rendered.clear(), model.data(index, role)), options.samples)
        hot = measure(lambda: model.data(index, role), options.samples * 10)
        add_result(results, "card_model.cold_data", 10000, cold)
        add_result(results, "card_model.repeated_data", 10000, hot)

    report = {
        "environment": {"platform": platform.platform(), "architecture": platform.machine(),
                        "python": platform.python_version(), "qtPlatform": os.environ.get("QT_QPA_PLATFORM", "")},
        "qmlParsingAndRenderingIncluded": False,
        "results": results,
    }
    payload = json.dumps(report, indent=2) + "\n"
    if options.output:
        options.output.parent.mkdir(parents=True, exist_ok=True)
        options.output.write_text(payload)
    else:
        print(payload, end="")
    assert application


if __name__ == "__main__":
    main()
