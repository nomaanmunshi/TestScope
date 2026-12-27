# Mutation evaluation

The benchmark copies the included telemetry fixture into a new temporary Git repository. It makes a base commit, builds with Clang coverage, indexes each suite, and collects 25 unmodified baseline runs. All 25 baseline runs passed.

It then applies the 15 patches in [mutations.json](benchmarks/mutations.json), each as a separate commit against the same base. It rebuilds before executing the full suite, the [predeclared manual map](benchmarks/manual_map.json), and TestScope. Strategy order rotates between mutations. The manual map has entries for headers and configuration as well as source files.

## Environment and command

Recorded on 2026-12-10:

| Field | Value |
| --- | --- |
| CPU | AMD EPYC 9V74 80-Core Processor |
| Exposed logical CPUs | 9; not a claim of dedicated CPU allocation |
| OS | Debian 13, Linux 6.18.64 x86_64, glibc 2.41 |
| Python | 3.12.16 |
| Compiler | Clang 21.1.5 |
| llvm-cov / llvm-profdata | 21.1.8 |
| CMake | 4.5.1 |
| Ninja | 1.13.2.git.kitware.jobserver-pipe-1 |
| GoogleTest | v1.15.2, archive SHA-256 verified |
| Build | Debug, `-fprofile-instr-generate -fcoverage-mapping -O0 -g` |
| Test workers | 2 |

Portable command with those tools on PATH:

```bash
python3 benchmarks/mutate_eval.py --out tmp/benchmark/results --site docs
```

The `command` field of [results.json](benchmarks/results/results.json) records the invocation with machine-specific paths and runner label normalized for publication. The dashboard export uses the same normalization. The [original captured result](https://github.com/nomaanmunshi/TestScope/blob/32eb43a2f0410bd0ce49aaed4b3f6932bbf90264/benchmarks/results/results.json) preserves the exact executed command, original runner identifier and all raw values. No measurements, outcomes, software versions or test counts have been changed. Actual console output is in [run.log](benchmarks/results/run.log). [results.csv](benchmarks/results/results.csv) contains per-mutation timings and statuses. The exported [dashboard data](docs/data.json) includes normalized executions and process logs.

## Results

| Metric | Full suite | Manual map | TestScope |
| --- | ---: | ---: | ---: |
| Mutations detected by assertions | 14 | 13 | 14 |
| Relative recall | 14 / 14 | 13 / 14 | 14 / 14 |
| Median test execution wall time | 57.31 ms | 38.17 ms | 34.59 ms |

The manual map missed `negative-value-escape`. The failing assertion is in Replay; the manual map connects limits.cpp only to Limits. Base coverage connects that file to both suites. This is one observed failure of this map, not evidence that every manual mapping performs poorly.

`configuration-failure` intentionally fails CMake configuration. No tests run for that mutation. Its build log is retained separately and it is excluded from the recall denominator.

Selection took a median 113.86 ms. Selection plus selected test execution took a median 155.88 ms. Base coverage indexing took 492.42 ms. Shared rebuilds, database ingestion, report generation, and initial compilation are excluded from the test execution timings. The raw ledger records mutation rebuild costs separately.

The benchmark retained 67 runs, 265 suite processes, and 954 individual test executions. It found no suspected flaky groups in these deterministic runs. Synthetic flaky tests and controlled slowdown experiments are not included in this release.

## Interpretation

The selector retained detection of all assertion-detected mutations in this experiment. Its selection cost exceeded the execution time saved. There is no demonstrated overall speedup here.

This is a functional experiment on a small fixture. One observation per strategy per mutation does not establish a stable speedup distribution. Fixture tests use real repeated parsing, statistics, and trace operations; they do not sleep to inflate execution time. A subsequent [AxialTrace evaluation](AXIALTRACE.md) extends the experiment to a second C++ codebase. Larger suites and historical production regressions remain unevaluated.
