"""Streaming CSV reader: yields lists of raw rows ("chunks") in arrival order.

The file is never loaded whole - only one chunk at a time is held in memory.
"""
import csv

EXPECTED_HEADER = ["ingest_seq", "ts", "cell_id", "dl_bytes_total", "prb_util",
                   "rrc_conn", "drop_calls", "call_attempts", "avail_sec"]


def read_chunks(path, chunk_size, progress=None):
    """Yield chunks (lists of csv rows). `progress` is a 1-item list updated with bytes read."""
    def counted_lines(f):
        for line in f:
            if progress is not None:
                progress[0] += len(line)
            yield line

    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.reader(counted_lines(f))
        header = next(reader)
        if header != EXPECTED_HEADER:
            raise ValueError(f"Unexpected KPI header: {header}")
        chunk = []
        for row in reader:
            chunk.append(row)
            if len(chunk) >= chunk_size:
                yield chunk
                chunk = []
        if chunk:
            yield chunk
