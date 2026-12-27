# TestScope

TestScope collects GoogleTest results in SQLite. It maps executed C++ source files to test suites with LLVM coverage, selects suites for a Git change, and exports a static dashboard.

The dashboard includes run logs, selection explanations, coverage links, inconsistent test outcomes, and timing comparisons. It uses HTML, CSS, and JavaScript without a frontend build step. The Python core has no runtime dependencies. SciPy is optional.

## Run

Requirements: Python 3.11+, Git, CMake 3.20+, Ninja, and Clang with matching-major `llvm-cov` and `llvm-profdata`. The benchmark downloads GoogleTest v1.15.2 and verifies its SHA-256.

From a checkout, run these three commands:

```bash
python3 -m pip install -e .
python3 benchmarks/mutate_eval.py --out tmp/benchmark/results --site docs
testscope serve --dir docs
```

Open the address printed by `serve`. The committed `docs` directory already contains measured results. Rerunning the benchmark creates a new measurement; it refuses to overwrite an existing results database.

## Use on another repository

Build with Clang flags `-fprofile-instr-generate -fcoverage-mapping -O0 -g`. Supply each GoogleTest binary explicitly, relative to the repository root. Keep the database outside that repository or ignore it in Git.

```bash
testscope collect --repo ./repo --build-dir build-cov --binary build-cov/tests --workers 4 --db results.sqlite
testscope index-coverage --repo ./repo --build-dir build-cov --binary build-cov/tests --db results.sqlite
testscope select --repo ./repo --build-dir build-cov --binary build-cov/tests --base <indexed-base-sha> --head HEAD --db results.sqlite --execute
testscope analyze --db results.sqlite --out report.html --site docs
```

Index a clean base commit first; every discovered test must pass without skips during coverage indexing. Snapshots created before result verification must be indexed again. Check out the changed commit before selecting. Selection rebuilds the head and uses coverage from the exact base, build configuration, and suite inventory. Header, configuration, unknown, and unmapped changes run the full suite. An empty selection does not create a passing test run.

## Measured result

One run on an AMD EPYC 9V74 host exposing 9 logical CPUs, Linux x86_64 / Debian 13, Python 3.12.16, Clang 21.1.5, LLVM coverage tools 21.1.8, Debug instrumentation, and 2 workers. The fixture has 18 enabled tests in 5 suites.

| Strategy | Detected mutations | Median test wall time |
| --- | ---: | ---: |
| Full suite | 14 / 14 | 57.31 ms |
| Predeclared manual map | 13 / 14 | 38.17 ms |
| TestScope | 14 / 14 | 34.59 ms |

Median selection cost was **113.86 ms**. Median selection plus selected test execution was **155.88 ms**. Coverage indexing cost **492.42 ms** once at the base. This experiment does not demonstrate an overall speedup on the small fixture.

These are artificial mutations, not production bugs. A fifteenth mutation failed during configuration and is excluded from test recall. [Commands, raw output, and methodology](BENCHMARKS.md) are retained.

## Checks

```bash
python3 -m unittest discover -s tests -v
```

Compiled integration checks require the toolchain above. Missing tools produce explicit skips. Browser checks use Playwright as a development tool: `python3 tests/browser_smoke.py` after installing Playwright and its Chromium browser.

## Limits

- Selection is file-level. Headers trigger a full run; there is no transitive include parser. Historical coverage cannot guarantee detection of newly introduced dependencies.
- The original fixture experiment covers one small fixture, one machine, and one execution per strategy per mutation. A separate controlled AxialTrace evaluation is documented in [AXIALTRACE.md](AXIALTRACE.md). Neither experiment establishes performance on ABB software.
- GitHub Pages displays exported results. It cannot run local C++ tests. Flakiness is suspected from mixed outcomes; quarantine is never automatic. Timing warnings require comparable runs and do not establish causation.

The Dockerfile fixes the Ubuntu image digest and Clang major version. Apt package revisions are not locked. The image has not been built in the development environment.

Apache-2.0. See [LICENSE](LICENSE).

## Cross-run CI history and selection profiling

`select` now reports per-stage timings, including Git validation and diff, build,
executable discovery, snapshot lookup and coverage lookup. The full test inventory
(including case names) must match the indexed base. `select --execute` reuses the
build already performed during selection. Historical timing records above remain unchanged.

Each CI attempt can export its normalized results and raw reports in a separate
JSON artifact. To aggregate two downloaded `ci-history.json` artifacts, run:

```bash
testscope import-ci --db tmp/history.sqlite /path/to/first/ci-history.json /path/to/second/ci-history.json
testscope ci-history --db tmp/history.sqlite
testscope analyze --db tmp/history.sqlite --site tmp/history-dashboard
```

Import is atomic per artifact, namespaced by repository, workflow run and attempt.
Identical imports are no-ops; conflicting versions are rejected. Process errors
remain errors. This collects existing test runs, not reusable coverage snapshots.
CI benchmark artifacts are controlled fixture experiments, not production results.

## External evaluation: AxialTrace

Use a clean checkout of AxialTrace, matching Clang/LLVM tools, and a fresh output directory:

```bash
python benchmarks/external_eval.py --repo ../AxialTrace --out tmp/axialtrace-evaluation --repeats 5
```

The script uses a disposable checkout, indexes a passing base, applies four controlled
mutations, alternates full and selected execution order, and records actual paired
wall times plus selection phases and a shared rebuild. It evaluates GoogleTest tests
only, not AxialTrace's CLI/viewer checks. The output is a new experiment, not evidence
of a speedup until measured. Previous fixture results and raw evidence are unchanged.


## Recorded AxialTrace results

Across 20 paired observations of four controlled mutations, TestScope
retained every failing test detected by the full suite. Median pipeline
time was 181.33 ms versus 129.05 ms for the full suite.
Selection overhead exceeded the execution savings.

[Methodology and recorded evidence](AXIALTRACE.md)
