# Design corrections in version 0.1

| Original issue | Implemented behavior |
| --- | --- |
| Diff line numbers could be compared with coverage from another revision. | Selection uses files from an exact base snapshot. Shifted source lines do not change the file lookup. |
| Commit and suite were insufficient coverage identities. | Snapshots include repository, commit, build key, executable inventory, and completion state. |
| Suite names could collide across executables. | Execution and coverage records include the executable path. |
| Missing or corrupt reports could conceal process failures. | Process status, exit code, logs, timeout, report errors, and normalized assertions are retained separately. |
| Disabled GoogleTest entries could be mistaken for executed tests. | Disabled entries are excluded from discovery and NOTRUN report entries are not ingested as executions. |
| Foreign keys were declared without being enabled. | Every database connection enables foreign keys; writes use transactions. |
| JSON coverage segments were treated as individual covered lines. | LLVM exports LCOV; executed DA records provide line numbers. |
| Coverage profiles could collide or dirty the worktree. | Each invocation uses a temporary directory and process-specific profile filename. |
| A regex include graph was presented as a safety guarantee. | Headers conservatively select the full suite in this release. |
| Filter order was assumed to control execution order. | Suites run as separate processes. Previously measured longer suites are submitted first. |
| Mixed environments and builds could produce false timing comparisons. | Comparisons partition by repository, environment, compiler/build identity, executable, and test. Selected runs are excluded. |
| Mixed outcomes were labelled confirmed flakes and automatically quarantined. | Reports label suspected flakiness. Tests are never automatically excluded. |
| Manual-map failure and 100% recall were predetermined. | The baseline is declared before measurement. Recall uses mutations actually detected by full-suite assertions. |
| Selected-test time could be marketed as overall time saved. | Selection and indexing costs are recorded; the measured overall limitation is stated. |
| A fixture integer subtraction could overflow. | Trace differences use 64-bit arithmetic and an extreme-value regression check. |
| Imported HTML-like metadata could reach report markup. | Text is escaped, numeric fields are validated, and embedded JSON escapes less-than characters. Invalid imports preserve the existing snapshot. |

The cleaned implementation is in [testscope](testscope/). [tests](tests/) contains parser, storage, analysis, process-failure, compiled integration, and browser checks. No existing candidate repository was supplied; this is a new implementation from the reviewed specification.
