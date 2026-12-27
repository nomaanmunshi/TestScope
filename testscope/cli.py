import argparse
import functools
import http.server
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from . import analyzer, ci_history, coverage, db, report, runner, selector


def parser():
    root = argparse.ArgumentParser(prog="testscope", description="Collect and inspect measured GoogleTest results.")
    root.add_argument("--version", action="version", version="TestScope 0.1.0")
    commands = root.add_subparsers(dest="action", required=True)
    for action in ("collect", "index-coverage", "select"):
        command = commands.add_parser(action)
        command.add_argument("--repo", required=True, type=Path)
        command.add_argument("--build-dir", required=True, type=Path)
        command.add_argument("--binary", action="append", required=True,
                             help="Executable path relative to --repo; repeat for multiple binaries")
        command.add_argument("--db", required=True, type=Path)
        command.add_argument("--timeout", type=float, default=60)
        if action in ("collect", "select"):
            command.add_argument("--workers", type=int, default=1)
            command.add_argument("--runner-id")
        if action == "index-coverage":
            command.add_argument("--llvm-cov", default="llvm-cov")
            command.add_argument("--llvm-profdata", default="llvm-profdata")
        if action == "select":
            command.add_argument("--base", required=True)
            command.add_argument("--head", default="HEAD")
            command.add_argument("--execute", action="store_true")
    command = commands.add_parser("analyze")
    command.add_argument("--db", required=True, type=Path)
    command.add_argument("--out", type=Path)
    command.add_argument("--site", type=Path)
    command.add_argument("--benchmark", type=Path, help="Measured mutation benchmark JSON")
    command = commands.add_parser("export-ci", help="Export measured runs with CI provenance")
    command.add_argument("--db", required=True, type=Path)
    command.add_argument("--out", required=True, type=Path)
    command.add_argument("--repository", required=True)
    command.add_argument("--workflow-run", required=True, type=int)
    command.add_argument("--attempt", required=True, type=int)
    command.add_argument("--commit", required=True)
    command = commands.add_parser("import-ci", help="Merge measured CI artifacts without duplicate runs")
    command.add_argument("--db", required=True, type=Path)
    command.add_argument("artifacts", nargs="+", type=Path)
    command = commands.add_parser("ci-history")
    command.add_argument("--db", required=True, type=Path)
    command = commands.add_parser("serve")
    command.add_argument("--dir", type=Path, default=Path("docs"))
    command.add_argument("--port", type=int, default=8080)
    return root


def run(args):
    if args.action == "serve":
        directory = args.dir.resolve()
        if not (directory / "index.html").is_file():
            raise ValueError("Dashboard directory has no index.html; run analyze --site first.")
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))
        with http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
            print(f"TestScope: http://127.0.0.1:{server.server_port}", flush=True)
            server.serve_forever()
        return 0
    connection = db.connect(args.db)
    try:
        if args.action == "export-ci":
            result = ci_history.export_artifact(connection, args.out, args.repository,
                                                args.workflow_run, args.attempt, args.commit)
        elif args.action == "import-ci":
            result = {"artifacts": [ci_history.import_artifact(connection, path) for path in args.artifacts]}
        elif args.action == "ci-history":
            result = {"artifacts": ci_history.history(connection)}
        elif args.action == "collect":
            result = runner.collect(connection, args.repo, args.build_dir, args.binary,
                                    args.workers, args.timeout, args.runner_id)
        elif args.action == "index-coverage":
            result = coverage.index_coverage(connection, args.repo, args.build_dir, args.binary,
                                             args.llvm_cov, args.llvm_profdata, args.timeout)
        elif args.action == "select":
            result = selector.select(connection, args.repo, args.build_dir, args.binary, args.base, args.head, workers=args.workers)
            if args.execute and result["selected"]:
                result["execution"] = runner.collect(connection, args.repo, args.build_dir, args.binary,
                                                      args.workers, args.timeout, args.runner_id,
                                                      selection=result, rebuild=False)
        else:
            if not args.out and not args.site:
                raise ValueError("Provide --out report.html, --site docs, or both.")
            result = analyzer.snapshot(connection)
            if args.benchmark:
                result["benchmark"] = json.loads(args.benchmark.read_text())
            written = report.write_report(result, args.out, args.site)
            result = {"written": written, "runs": len(result["runs"]),
                      "suspected_flakes": len(result["flakes"])}
        print(json.dumps(result, indent=2, allow_nan=False))
        execution = result.get("execution", result)
        return 1 if execution.get("status") in ("FAIL", "ERROR") else 0
    finally:
        connection.close()


def main():
    try:
        return run(parser().parse_args())
    except KeyboardInterrupt:
        return 130
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error, subprocess.SubprocessError) as error:
        print(f"testscope: {error}", file=sys.stderr)
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            print(error.stderr, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
