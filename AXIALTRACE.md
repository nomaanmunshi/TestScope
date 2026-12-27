# AxialTrace external evaluation

Recorded on 27 December 2026.

## Methodology

- Source revision: `313b0d8798daee8a3771119254f06dad268a02b7`
- Operating system: macOS-26.5.1-arm64-arm-64bit
- Architecture: arm64
- Logical CPUs: 10
- Python: 3.12.16
- Compiler: Homebrew clang version 23.1.8
- Workers: 2
- Four controlled mutations, five paired repetitions each.
- Alternating execution order and shared incremental builds.
- GoogleTest executables only; CLI and viewer tests excluded.

## Results

| Metric | Result |
|---|---:|
| Valid paired observations | 20/20 |
| Regression detection retained | 20/20 |
| All failing tests retained | 20/20 |
| Median full pipeline | 129.05 ms |
| Median selected pipeline | 181.33 ms |
| Relative median overhead | 40.5% |

## Per-mutation comparison

| Mutation | Full (ms) | Selected (ms) | Full fallback |
|---|---:|---:|---|
| encoder-rounds-down | 129.79 | 182.96 | False |
| stop-one-tick-late | 129.34 | 181.19 | False |
| replay-stop-one-tick-late | 128.10 | 147.13 | False |
| header-change-fallback | 128.89 | 190.83 | True |

## Interpretation

TestScope retained every failing test observed in this experiment.
Selection overhead exceeded the saved execution time.
The experiment does not demonstrate an end-to-end speedup.

The four mutations are artificial. Repeated observations are not
independent regressions and do not establish universal recall.

## Reproduction

```bash
python benchmarks/external_eval.py \
  --repo ../AxialTrace \
  --out tmp/axialtrace-reproduction \
  --workers 2 --repeats 5
```

[Recorded benchmark data](benchmarks/results/axialtrace/external-results.json)
