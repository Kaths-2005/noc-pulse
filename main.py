"""NOC PULSE command line.

  python main.py ingest [--workers N]    stream kpi_5min.csv into SQLite
  python main.py analyze                 run all detections, print headline numbers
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


def cmd_analyze(a):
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
    sub.add_parser("analyze").set_defaults(fn=cmd_analyze)
    sub.add_parser("benchmark").set_defaults(fn=cmd_benchmark)
    s = sub.add_parser("serve"); s.add_argument("--port", type=int, default=8000); s.set_defaults(fn=cmd_serve)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
