import re
import time
from urllib.request import urlopen

from prometheus_client.parser import text_string_to_metric_families
from rich import box
from rich.console import Console
from rich.table import Table

METRICS_URL = "http://localhost:9998/metrics"
MEASURE_SECONDS = 120

Snapshot = dict[tuple[str, tuple[tuple[str, str], ...]], float]
Series = dict[tuple[str, ...], float]


def fetch_snapshot() -> Snapshot:
    with urlopen(METRICS_URL, timeout=5) as response:
        text = response.read().decode("utf-8")

    snapshot: Snapshot = {}
    for family in text_string_to_metric_families(text):
        for sample in family.samples:
            snapshot[(sample.name, tuple(sorted(sample.labels.items())))] = sample.value
    return snapshot


def select(
    snapshot: Snapshot,
    metric: str,
    label_names: tuple[str, ...],
    state: str,
) -> Series:
    selected: Series = {}
    for (name, labels), value in snapshot.items():
        if name != metric:
            continue
        label_map = dict(labels)
        if label_map.get("state") != state:
            continue
        key = tuple(label_map.get(label, "") for label in label_names)
        selected[key] = value
    return selected


def deltas(before: Series, after: Series) -> Series:
    changes: Series = {}
    for key, end in after.items():
        start = before.get(key)
        if start is None:
            # Series appeared during the window and started at zero.
            changes[key] = end
        elif end >= start:
            changes[key] = end - start
        else:
            # Counter reset (path or session restarted).
            changes[key] = end
    return changes


def by_stream(values: Series, path_index: int) -> dict[str, float]:
    streams: dict[str, float] = {}
    for key, value in values.items():
        stream = key[path_index].removesuffix("_sub")
        streams[stream] = streams.get(stream, 0.0) + value
    return streams


def sort_key(name: str) -> list[int | str]:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name)]


def render(rows: list[tuple[str, float, float, float, float]]) -> Table:
    table = Table(box=box.SIMPLE_HEAD)
    table.add_column("stream", no_wrap=True)
    for title in (
        "RTSP in (bytes)",
        "RTSP in (Mbps)",
        "WebRTC out (bytes)",
        "WebRTC out (Mbps)",
    ):
        table.add_column(title, justify="right", no_wrap=True)

    for name, rtsp_bytes, rtsp_mbps, webrtc_bytes, webrtc_mbps in rows:
        table.add_row(
            name,
            f"{rtsp_bytes:,.0f}",
            f"{rtsp_mbps:.2f}",
            f"{webrtc_bytes:,.0f}",
            f"{webrtc_mbps:.2f}",
        )

    totals = [sum(row[column] for row in rows) for column in range(1, 5)]
    if rows:
        table.add_section()
    table.add_row(
        "TOTAL",
        f"{totals[0]:,.0f}",
        f"{totals[1]:.2f}",
        f"{totals[2]:,.0f}",
        f"{totals[3]:.2f}",
        style="bold",
    )
    return table


def main() -> None:
    before = fetch_snapshot()
    start = time.monotonic()
    time.sleep(MEASURE_SECONDS)
    end = time.monotonic()
    after = fetch_snapshot()
    elapsed = end - start

    rtsp_before = select(before, "paths_inbound_bytes", ("name",), state="ready")
    rtsp_after = select(after, "paths_inbound_bytes", ("name",), state="ready")
    rtsp_deltas = deltas(rtsp_before, rtsp_after)

    webrtc_before = select(
        before, "webrtc_sessions_bytes_sent", ("id", "path"), state="read"
    )
    webrtc_after = select(
        after, "webrtc_sessions_bytes_sent", ("id", "path"), state="read"
    )
    webrtc_deltas = deltas(webrtc_before, webrtc_after)

    rtsp_streams = by_stream(rtsp_deltas, path_index=0)
    webrtc_streams = by_stream(webrtc_deltas, path_index=1)

    streams = sorted(set(rtsp_streams) | set(webrtc_streams), key=sort_key)
    rows = []
    for stream in streams:
        rtsp_bytes = rtsp_streams.get(stream, 0.0)
        webrtc_bytes = webrtc_streams.get(stream, 0.0)
        rows.append(
            (
                stream,
                rtsp_bytes,
                rtsp_bytes * 8 / elapsed / 1_000_000,
                webrtc_bytes,
                webrtc_bytes * 8 / elapsed / 1_000_000,
            )
        )

    console = Console()
    if not console.is_terminal:
        # Rich falls back to 80 columns when piped, which truncates the table.
        console = Console(width=120)
    console.print(f"Measured over {elapsed:.2f}s\n")
    console.print(render(rows))


if __name__ == "__main__":
    main()
