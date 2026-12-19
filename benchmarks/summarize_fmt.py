"""Summarize a complete fmt_eval.py raw result. Units are milliseconds."""
import json
import math
import sys
from pathlib import Path
from statistics import median


def summarize(data):
    runs = data["runs"]
    methods = ["full", "manual", "original", "updated"]
    reps = max(r["repetition"] for r in runs) + 1
    changes = list(data["build_ms"])
    pairs = {(r["change"], r["repetition"], r["strategy"]): r for r in runs}
    expected = {(c, i, m) for c in changes for i in range(reps) for m in methods}
    if set(pairs) != expected or len(pairs) != len(runs) or len(changes) != 3 or reps < 2:
        raise ValueError("Incomplete panel or duplicate measurements")
    if any(r["status"] not in ("PASS", "FAIL") for r in runs):
        raise ValueError("Process errors in results")
    print("# fmt measurements\n")
    print(f'{data["cases"]} enabled tests. All times in milliseconds. One fresh SQLite connection per method '
          f'on the first pass, then {reps-1} passes sharing one connection per change. '
          'No filesystem cache flush. Wall time covers test processes. Total includes planning, '
          'discovery and persistence after a common build.\n')
    print(f'Indexing at base took {data["index_ms"]["original"]:.1f} ms originally '
          f'and {data["index_ms"]["updated"]:.1f} ms on the revised implementation.\n')
    for change in changes:
        def group(method):
            return [pairs[change, i, method] for i in range(reps)]
        full = group("full")
        print(f'## {change}\n')
        print('| Method | Cases | % | Plan median | Wall median | First total | Warm median | Warm range | Fallbacks | Failures found / missed |')
        print('|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
        for method in methods:
            rows = group(method)
            first = rows[0]
            warm = [r["end_to_end_ms"] for r in rows[1:]]
            expected_failures = {(i, *case) for i, r in enumerate(full) for case in r["failures"]}
            observed = {(i, *case) for i, r in enumerate(rows) for case in r["failures"]}
            print(f'| {method} | {first["tests"]} | {first["selected_pct"]:.1f} '
                  f'| {median(r["selection_ms"] for r in rows):.1f} | {median(r["wall_ms"] for r in rows):.1f} '
                  f'| {first["end_to_end_ms"]:.1f} | {median(warm):.1f} | {min(warm):.1f}–{max(warm):.1f} '
                  f'| {sum(r["fallback"] for r in rows)}/{reps} '
                  f'| {len(expected_failures & observed)} / {len(expected_failures - observed)} |')
        saving = median(a["end_to_end_ms"] - b["end_to_end_ms"]
                        for a, b in zip(full[1:], group("updated")[1:]))
        if all(r["fallback"] for r in group("updated")):
            print(f'\nMedian paired warm difference (full minus updated) was {saving:.1f} ms. '
                  'Both executed the full panel, so variation cannot be credited to pruning. '
                  'No selection break-even applies.\n')
            continue
        point = (f'{math.ceil(data["index_ms"]["updated"] / saving)} similar changes to repay the base index'
                 if saving > 0 else 'no break-even under this workload')
        print(f'\nMedian paired warm saving vs full was {saving:.1f} ms. '
              f'Assuming identical savings and a reusable base, this implies {point}.\n')


if __name__ == "__main__":
    summarize(json.loads(Path(sys.argv[1]).read_text()))
