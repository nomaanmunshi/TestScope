# TestScope

TestScope collects GoogleTest results in SQLite. It maps executed C++ source files to test suites with LLVM coverage, selects suites for a Git change, and exports a static dashboard.

The dashboard includes run logs, selection explanations, coverage links, inconsistent test outcomes, and timing comparisons. It uses HTML, CSS, and JavaScript without a frontend build step. The Python core has no runtime dependencies. SciPy is optional.

## Run

Requirements: Python 3.11+, Git, CMake 3.20+, Ninja, and Clang with matching-major `llvm-cov` and `llvm-profdata`. The benchmark downloads GoogleTest v1.15.2 and verifies its SHA-256.

From a checkout, run these three commands:

```bash
python3 -m pip install -e .
python3 benchmarks/mutate_eval.py --out tmp/benchmark/results --site tmp/benchmark/site
testscope serve --dir tmp/benchmark/site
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

Index a clean, passing base commit first. Check out the changed commit before selecting. Selection rebuilds the head and uses coverage from the exact base, build configuration, and suite inventory. Header, configuration, unknown, and unmapped changes run the full suite. An empty selection does not create a passing test run.

## From a C++ edit to a test run

```mermaid
flowchart TD
    A["Clean base and instrumented binaries"] --> B["Run suites and validate case reports"]
    B --> C["Merge LLVM profiles into SQLite line links"]
    D["Head build and Git diff"] --> E{"Safe change and matching snapshot?"}
    C --> E
    E -->|No| F["Run all supplied suites"]
    E -->|Yes| G["Union suites covering changed files"]
    G --> H["Validate inventory and collect results"]
    F --> H
    H --> I["SQLite history and HTML report"]
```

The Python modules in [testscope](testscope) separate discovery, coverage, selection, execution and reporting. [Tests](tests) cover invalid inputs and real builds. A dirty checkout or failed build stops the command. No diff or a documentation-only diff skips execution. Use a full run if Markdown or reStructuredText feeds your build.

The source-file lookup uses the existing SQLite covering primary key. For D edited files and L links the selector makes D indexed searches, scans matching rows and sorts the chosen binary-suite pairs. Snapshot discovery also checks the case inventory. Indexing uses memory proportional to unique executed line-suite links, while discovery and test processes often cost more than SQLite lookup. See the [profile and experiments](benchmarks/results/validation/) and [interview exercises](INTERVIEW.md).

## Independent codebase evaluation

On a [pinned fmt revision](benchmarks/results/validation/README.md), two artificial edits to src/os.cc each selected 64 of 136 tests across an explicit five-binary panel. The selected runs observed all three failing cases found by the panel across the two edits. This is a local experiment on third-party code. It establishes neither universal recall nor upstream adoption.

## Historical telemetry measurement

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
- The telemetry experiment uses one execution per strategy per mutation. The fmt panel is a subset of upstream tests. Run a periodic full suite and reindex after changes to external libraries, generators or build inputs outside the fingerprint.
- GitHub Pages displays exported results. It cannot run local C++ tests. Flakiness is suspected from mixed outcomes; quarantine is never automatic. Timing warnings require comparable runs and do not establish causation.

The Dockerfile fixes the Ubuntu image digest and Clang major version. Apt package revisions are not locked. The image has not been built in the development environment.

Apache-2.0. See [LICENSE](LICENSE).
