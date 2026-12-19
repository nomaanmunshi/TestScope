"""Measure selection on a disposable fmt checkout with a fixed GoogleTest panel."""
import argparse
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from testscope import common, coverage, db, runner, selector

BASE = "123913715afeb8a437e6388b4473fcc4753e1c9a"
ORIGINAL = "b39f82d49b6f6594e6047987c6ed05c76cad89f5"
BINS = [f"build/bin/{name}-test" for name in ("args", "base", "color", "os", "posix-mock")]
MUTATIONS = [
    ("read-error-message", "src/os.cc", '"cannot read from file"', '"unexpected read error"'),
    ("zero-file-size", "src/os.cc", "return file_stat.st_size;", "return 0;"),
    ("header-comment", "include/fmt/os.h", "return fd_;", "return fd_;  /* unchanged */"),
]


def old_package(work):
    root = Path(__file__).resolve().parents[1]
    src = work / "original"
    src.mkdir()
    for name in ("__init__.py", "common.py", "runner.py", "selector.py", "static_deps.py",
                 "db.py", "schema.sql", "coverage.py"):
        (src / name).write_bytes(subprocess.check_output(
            ["git", "show", ORIGINAL + ":testscope/" + name], cwd=root))
    sys.path.insert(0, str(work))
    for module in ("selector", "coverage", "runner"):
        importlib.import_module("original." + module)
    return sys.modules["original"]


def prepare(work):
    repo = work / "fmt"
    subprocess.run(["git", "clone", "--branch", "11.1.4", "--depth", "1",
                    "https://github.com/fmtlib/fmt.git", repo], check=True)
    if common.revision(repo, "HEAD") != BASE:
        raise ValueError("Unexpected upstream revision")
    subprocess.run(["cmake", "-S", ".", "-B", "build", "-G", "Ninja", "-DFMT_TEST=ON",
                    "-DCMAKE_CXX_COMPILER=clang++", "-DCMAKE_BUILD_TYPE=Debug",
                    "-DCMAKE_CXX_FLAGS=-fprofile-instr-generate -fcoverage-mapping -O0 -g"],
                   cwd=repo, check=True)
    subprocess.run(["cmake", "--build", "build"], cwd=repo, check=True)
    subprocess.run(["ctest", "--test-dir", "build", "--output-on-failure"], cwd=repo, check=True)
    return repo


def mutate(repo, mutation):
    name, file, before, after = mutation
    common.git(repo, "checkout", "--detach", BASE)
    path = repo / file
    source = path.read_text()
    if source.count(before) != 1:
        raise ValueError(f"Ambiguous mutation {name}")
    path.write_text(source.replace(before, after))
    common.git(repo, "-c", "user.name=TestScope", "-c", "user.email=benchmark@example.invalid",
               "commit", "-m", "controlled edit: " + name, "--", file)
    started = time.monotonic()
    subprocess.run(["cmake", "--build", "build"], cwd=repo, check=True)
    return (time.monotonic() - started) * 1000


def manual_plan(repo, file, inventory):
    chosen = BINS if file.endswith(".h") else ["build/bin/os-test", "build/bin/posix-mock-test"]
    return {"head": common.revision(repo, "HEAD"), "full": file.endswith(".h"),
            "selected": [{"binary": binary, "suite": suite}
                         for binary in chosen for suite in inventory[binary]]}


def measure(strategy, old, connection, repo, file, inventory):
    started = time.monotonic()
    plan = None
    engine = runner
    if strategy == "original":
        plan = old.selector.select(connection, repo, "build", BINS, BASE, "HEAD")
        engine = old.runner
    elif strategy == "updated":
        plan = selector.select(connection, repo, "build", BINS, BASE, "HEAD", rebuild=False)
    elif strategy == "manual":
        plan = manual_plan(repo, file, inventory)
    planning = (time.monotonic() - started) * 1000
    run = engine.collect(connection, repo, "build", BINS, workers=1, selection=plan, rebuild=False,
                         runner_id="fmt-linux")
    elapsed = (time.monotonic() - started) * 1000
    failures = connection.execute("""
        SELECT p.binary, t.suite, t.name FROM processes p
        JOIN test_executions t ON p.id=t.process_id WHERE p.run_id=? AND t.status='FAIL'
        ORDER BY p.binary,t.suite,t.name""", (run["run_id"],)).fetchall()
    return dict(strategy=strategy, selection_ms=planning, end_to_end_ms=elapsed,
                fallback=bool(plan and plan["full"]), failures=[list(row) for row in failures], **run)


def evaluate(work, repo, repeats):
    old = old_package(work)
    if common.revision(repo, "HEAD") != BASE:
        raise ValueError("Not at the pinned base")
    with (repo / ".git/info/exclude").open("a") as out:
        out.write("\n/temp\n/test-file*\n/default.profraw\n")
    inventory = {binary: runner.discover(repo / binary, repo) for binary in BINS}
    total = sum(len(cases) for suites in inventory.values() for cases in suites.values())
    output = {"upstream": BASE, "original": ORIGINAL, "cases": total, "inventory": inventory,
              "environment": common.environment("local-linux"), "index_ms": {}, "runs": [],
              "compiler": common.command(["clang++", "--version"], repo).splitlines()[0],
              "build_ms": {}}
    def save():
        (work / "fmt.json").write_text(json.dumps(output, indent=2, allow_nan=False) + "\n")

    database = work / "records.sqlite"
    con = db.connect(database)
    for label, module in (("original", old.coverage), ("updated", coverage)):
        started = time.monotonic()
        module.index_coverage(con, repo, "build", BINS)
        output["index_ms"][label] = (time.monotonic() - started) * 1000
        print("Index", label, output["index_ms"][label], flush=True)
        save()
    con.close()
    for order, mutation in enumerate(MUTATIONS):
        name, file, _, _ = mutation
        output["build_ms"][name] = mutate(repo, mutation)
        for rep in range(repeats):
            strategies = ["full", "manual", "original", "updated"]
            offset = (order + rep) % len(strategies)
            for label in strategies[offset:] + strategies[:offset]:
                if rep == 0:
                    con = db.connect(database)
                run = measure(label, old, con, repo, file, inventory)
                run.update(change=name, repetition=rep, selected_pct=100 * run["tests"] / total)
                output["runs"].append(run)
                save()
                print(name, rep, label, run["status"], run["tests"], flush=True)
                if run["status"] not in ("PASS", "FAIL"):
                    raise ValueError("Invalid run. Inspect records.sqlite")
                if rep == 0:
                    con.close()
            if rep == 0:
                con = db.connect(database)
        con.close()
    for row in output["runs"]:
        if row["strategy"] == "updated":
            full = next(r for r in output["runs"] if r["strategy"] == "full"
                        and (r["change"], r["repetition"]) == (row["change"], row["repetition"]))
            if full["failures"] != row["failures"]:
                raise ValueError("Updated strategy disagrees with full run. See fmt.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--repeats", type=int, default=4)
    args = parser.parse_args()
    if args.repeats < 2:
        parser.error("Use at least two repetitions")
    workspace = args.work.resolve()
    workspace.mkdir(parents=True)
    os.environ.setdefault("CMAKE_BUILD_PARALLEL_LEVEL", "2")
    os.environ["LLVM_PROFILE_FILE"] = os.devnull
    evaluate(workspace, prepare(workspace), args.repeats)
