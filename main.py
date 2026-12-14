"""NOC PULSE command line.

  python main.py ingest [--workers N]    stream kpi_5min.csv into SQLite
  python main.py backfill [--file F]     merge very-late rows (kpi_late.csv), highest ingest_seq wins
  python main.py analyze [--set KEY=VALUE]  run all detections, print headline numbers (A6, A7 ...)
  python main.py benchmark               run 1 and 4 workers, check equal results
  python main.py serve [--port 8000]     JSON API (standard library only)
Dashboard:  streamlit run dashboard/app.py
"""
import argparse
import json
import sys


def cmd_ingest(a):
    from pipeline.processor import run_pipeline
    stats = run_pipeline(workers=a.workers)
    print(json.dumps(stats, indent=2))


def cmd_backfill(a):
    from pipeline.backfill import run_backfill
    print(json.dumps(run_backfill(a.file), indent=2))


def apply_overrides(pairs):
    """--set KEY=VALUE changes a config.py value for this run only (what-if / change requests)."""
    import ast
    import config
    for pair in pairs or []:
        key, _, raw = pair.partition("=")
        if not hasattr(config, key):
            sys.exit(f"Unknown config key: {key}")
        try:
            value = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            value = raw
        setattr(config, key, value)
        print(f"config.{key} = {value!r}", file=sys.stderr)


def cmd_analyze(a):
    apply_overrides(a.set)
    from analysis.engine import compute_all, headline
    print(json.dumps(headline(compute_all()), indent=2))


def cmd_benchmark(a):
    from pipeline.benchmark import run_benchmark
    print(json.dumps(run_benchmark(), indent=2))


def cmd_serve(a):
    from api.server import serve
    serve(a.port)


def main(argv=None):
    p = argparse.ArgumentParser(prog="noc-pulse")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ingest"); s.add_argument("--workers", type=int, default=None); s.set_defaults(fn=cmd_ingest)
    s = sub.add_parser("analyze")
    s.add_argument("--set", action="append", metavar="KEY=VALUE", help="override a config.py value for this run")
    s.set_defaults(fn=cmd_analyze)
    s = sub.add_parser("backfill"); s.add_argument("--file", default=None); s.set_defaults(fn=cmd_backfill)
    sub.add_parser("benchmark").set_defaults(fn=cmd_benchmark)
    s = sub.add_parser("serve"); s.add_argument("--port", type=int, default=8000); s.set_defaults(fn=cmd_serve)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
