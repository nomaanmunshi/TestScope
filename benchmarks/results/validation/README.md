# Regression selection on two codebases

Measurements on 19 December 2026 used a shared Linux x86-64 host exposing 9 logical CPUs, Intel Xeon Platinum 8573C, Python 3.12.16, CMake 4.5.1, Ninja 1.13.2 and Clang/LLVM 19.1.7. Builds used Debug instrumentation. The machine was running other work. Durations are observations, not controlled estimates of code speedup.

## Included telemetry fixture

Each run starts from a separate generated Git repository. The fixture has 18 enabled cases in five suites. All 25 unmodified baseline runs passed each time. The manual strategy caught 13 of the 14 assertion-detected mutations. Both TestScope versions caught 14, with full fallback in four of the 14 changes. One deliberately invalid CMake configuration is excluded from all test denominators.

| Implementation | Full wall median | Manual wall median | Selected wall median | Plan median | Paired plan + selected median | Base indexing |
|---|---:|---:|---:|---:|---:|---:|
| [Historical publication](../../../BENCHMARKS.md) | 57.31 | 38.17 | 34.59 | 113.86 | 155.88 | 492.42 |
| [Original rerun](before.csv) | 548.12 | 179.36 | 198.09 | 1563.94 | 1792.89 | 4584.55 |
| [Updated rerun](after.csv) | 158.57 | 100.02 | 100.19 | 104.92 | 244.17 | 1224.70 |

All figures in milliseconds. Use the selection time on the automated row only. The CSV repeats that mutation-level value on all strategies. Paired totals add each mutation's plan to its own test wall time before taking the median. This historical metric excludes common rebuilds, runner setup and database ingestion. The fmt experiment below also measures full elapsed time.

**Decision:** Run the full telemetry suite. Planning outweighed the shorter selected test time in both reruns. Absolute historical times did not reproduce. The change in full-suite and index times between reruns shows why attributing the apparent plan improvement solely to the implementation would be unsound. See [baseline log](before.log), [updated log](after.log) and [42-check run](tests.log).

## Where time went

The [original integration profile](profile.txt) attributes 62.735 of 66.173 cumulative selection seconds to seven direct CMake build calls. These include required rebuilds after real changes. Five database helpers together took about a millisecond. SQLite EXPLAIN QUERY PLAN showed a covering primary-key search on snapshot and file with a temporary tree for DISTINCT. No further index was justified. The changes avoid a redundant build after explicit compilation, avoid resolving HEAD twice, and iterate candidate snapshots until a matching inventory appears. The CLI still builds once before selection. Coverage is collected once per base and reused across all controlled edits. The selector still rediscovers the executable inventories.

## Independent upstream code, controlled edits

[fmt 11.1.4](https://github.com/fmtlib/fmt/tree/123913715afeb8a437e6388b4473fcc4753e1c9a) supplied the code and tests. The untouched checkout passed all 21 CTest targets. The selection experiment uses a declared **panel of five binaries**, covering 27 suites and 136 enabled cases. It includes argument, base, colour, OS and POSIX mock tests. Full here means all 136 panel cases, not the entire upstream suite. The manual rule maps OS source edits to both OS binaries. The first edit alters a read error message, the second makes file size zero and the third only adds a header comment to force fallback. They share the same base. Each change uses four repetitions with rotating method order and one execution worker. No upstream review, external adoption or historical defect coverage is implied.

[Raw observations](fmt.json) include inventories, exact failing identities, base indexing, common rebuild durations and all timed attempts. [Computed comparisons](SUMMARY.md) show fresh-connection and warm-connection timings, ranges, fallback frequency, missed cases and break-even estimates. The first pass opens a new connection for each method before starting its timer. This is a cold SQLite page cache, not a cold OS cache. The warm passes share the same connection. No claim is made about a machine after reboot. The manual rule and full panel do not pay indexing costs. Original and updated code use their respective snapshot keys within one database. Setup, opening the database, report export and the shared required build are outside the elapsed timer. The original selector repeats a CMake build check inside planning.

## Reproduce from a full Git checkout

Run from the root with a matching Clang toolchain on PATH. The comparison reads the original implementation from Git history at b39f82d49b6f6594e6047987c6ed05c76cad89f5. The benchmark needs a fresh output directory and Linux with POSIX file tests. In the recorded run the pinned upstream tree had been built separately with the same options. The evaluator was called on that prepared checkout after rerunning the base build and CTest. The command below automates checkout as well.

```bash
export PYTHONPATH="$PWD"
python3 benchmarks/fmt_eval.py tmp/fmt-control --repeats 4
python3 benchmarks/summarize_fmt.py tmp/fmt-control/fmt.json
python3 benchmarks/mutate_eval.py --out tmp/new/results --site tmp/new/dashboard --runner-id shared-linux
git worktree add --detach tmp/old b39f82d49b6f6594e6047987c6ed05c76cad89f5
(cd tmp/old && PYTHONPATH="$PWD" python3 benchmarks/mutate_eval.py --out ../old-results --site ../old-dashboard --runner-id local-linux)
(cd tmp/old && PYTHONPATH="$PWD" python3 -m cProfile -o ../profile-base.bin -m unittest discover -s tests -p test_integration.py)
python3 -c 'import pstats; pstats.Stats("tmp/profile-base.bin").strip_dirs().print_callees("selector.py:16")'
```

The recorded telemetry runs used a local GoogleTest v1.15.2 checkout at b514bdc898e2951020cbdca1304b75f5950d1f59 via --gtest-source and TESTSCOPE_GTEST_SOURCE. The default fetch pins the same version. Never run this against untrusted build scripts or test binaries.

## Interpreting the control

The selector chose 64/136 cases for each source mutation, detecting one read-error failure and two size failures on every repetition. The manual panel chose 62/136 and matched every failing case too. Its warm median total was lower than the revised selector on both edits. The header forced the whole panel on four of four passes. Faster apparent header totals illustrate timing noise since no work was pruned. The estimates of 101 or 11 similar source changes to repay indexing are illustrative divisions using just three paired warm repetitions per mutation. Neither establishes sustained savings. The revised index took 10.41 s versus 7.78 s originally.

The [CTest and experiment log](fmt.log) starts at the unmodified suite. The [Chromium checks](browser.json) exercised 33 UI paths on the committed dashboard with no observed JavaScript errors. Optional axe scans were not run.
