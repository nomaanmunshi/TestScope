# fmt measurements

136 enabled tests. All times in milliseconds. One fresh SQLite connection per method on the first pass, then 3 passes sharing one connection per change. No filesystem cache flush. Wall time covers test processes. Total includes planning, discovery and persistence after a common build.

Indexing at base took 7784.1 ms originally and 10411.6 ms on the revised implementation.

## read-error-message

| Method | Cases | % | Plan median | Wall median | First total | Warm median | Warm range | Fallbacks | Failures found / missed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| full | 136 | 100.0 | 0.0 | 655.7 | 1058.3 | 593.2 | 577.1–1351.1 | 0/4 | 4 / 0 |
| manual | 62 | 45.6 | 17.1 | 125.0 | 245.6 | 380.6 | 259.5–485.8 | 0/4 | 4 / 0 |
| original | 64 | 47.1 | 609.0 | 145.7 | 475.1 | 1085.0 | 622.5–1329.8 | 0/4 | 4 / 0 |
| updated | 64 | 47.1 | 113.2 | 135.0 | 393.5 | 474.0 | 407.9–554.1 | 0/4 | 4 / 0 |

Median paired warm saving vs full was 103.1 ms. Assuming identical savings and a reusable base, this implies 101 similar changes to repay the base index.

## zero-file-size

| Method | Cases | % | Plan median | Wall median | First total | Warm median | Warm range | Fallbacks | Failures found / missed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| full | 136 | 100.0 | 0.0 | 2597.5 | 3817.5 | 2755.5 | 1455.7–3574.7 | 0/4 | 8 / 0 |
| manual | 62 | 45.6 | 13.0 | 601.3 | 1376.0 | 1151.3 | 790.7–1365.3 | 0/4 | 8 / 0 |
| original | 64 | 47.1 | 1129.1 | 266.8 | 967.9 | 2093.5 | 1463.5–2945.8 | 0/4 | 8 / 0 |
| updated | 64 | 47.1 | 349.4 | 413.8 | 623.1 | 1652.8 | 850.5–1776.9 | 0/4 | 8 / 0 |

Median paired warm saving vs full was 978.6 ms. Assuming identical savings and a reusable base, this implies 11 similar changes to repay the base index.

## header-comment

| Method | Cases | % | Plan median | Wall median | First total | Warm median | Warm range | Fallbacks | Failures found / missed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| full | 136 | 100.0 | 0.0 | 1536.8 | 1743.4 | 1936.5 | 746.2–2206.8 | 0/4 | 0 / 0 |
| manual | 136 | 100.0 | 4.8 | 1094.1 | 758.8 | 1413.7 | 1327.5–1834.8 | 4/4 | 0 / 0 |
| original | 136 | 100.0 | 655.3 | 1178.7 | 2996.2 | 2148.8 | 1045.8–2849.6 | 4/4 | 0 / 0 |
| updated | 136 | 100.0 | 352.0 | 929.1 | 1623.1 | 1467.9 | 1415.5–1492.4 | 4/4 | 0 / 0 |

Median paired warm difference (full minus updated) was 468.6 ms. Both executed the full panel, so variation cannot be credited to pruning. No selection break-even applies.
