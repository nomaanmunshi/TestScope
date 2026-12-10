"use strict";

const paths = {
  overview: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  runs: '<path d="m9 6 9 6-9 6z"/><circle cx="12" cy="12" r="10"/>',
  impact: '<path d="m13 2-9 12h7l-1 8 10-13h-7z"/>',
  coverage: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 10h18M10 10v11"/>',
  analytics: '<path d="M3 13h4l3-9 4 16 3-7h4"/>',
  environment: '<path d="M9 3h6v3l3 2 3-1 2 5-3 2v3l-5 3-3-2-3 2-5-3v-3l-3-2 2-5 3 1 3-2z"/><circle cx="12" cy="12" r="3"/>',
  terminal: '<rect x="2" y="4" width="20" height="16" rx="3"/><path d="m6 9 3 3-3 3m6 0h5"/>',
  folder: '<path d="M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v10H3z"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 4 2c-1 .6-1.5 1-1.5 2m0 3v.1"/>',
  upload: '<path d="M12 16V3m-5 5 5-5 5 5M4 16v5h16v-5"/>',
  download: '<path d="M12 3v13m-5-5 5 5 5-5M4 16v5h16v-5"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
  search: '<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/>',
  arrow: '<path d="M4 12h16m-6-6 6 6-6 6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  check: '<path d="m5 12 4 4L19 6"/><circle cx="12" cy="12" r="10"/>',
  shield: '<path d="m12 2 9 4v6c0 5-9 10-9 10S3 17 3 12V6z"/><path d="m8 12 3 3 5-6"/>',
  theme: '<path d="M20 14A8 8 0 0 1 10 4a8 8 0 1 0 10 10z"/>',
  branch: '<circle cx="6" cy="5" r="2"/><circle cx="18" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><path d="M6 7v10m12-10v2a4 4 0 0 1-4 4h-4a4 4 0 0 0-4 4"/>',
  copy: '<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M15 8V3H3v12h5"/>',
  source: '<path d="m8 7-5 5 5 5m8-10 5 5-5 5M14 4l-4 16"/>',
  external: '<path d="M14 3h7v7m0-7L10 14M10 3H3v18h18v-7"/>',
};
const views = {
  overview: ["YOUR TEST WORKSPACE", "Your tests.\nIn full view", "Explore run history, trace coverage, and understand every test selection."],
  runs: ["EVERY EXECUTION, ACCOUNTED FOR", "A record of every run", "Inspect test outcomes, process failures, and the original execution logs."],
  impact: ["CHANGES TO TESTS, EXPLAINED", "Select with evidence", "Base-revision coverage connects changed files to the suites that exercised them."],
  coverage: ["SOURCE FILES TO TEST SUITES", "See what your tests touch", "Observed executed lines, grouped by source file and test suite."],
  analytics: ["SIGNALS WORTH INVESTIGATING", "Keep your tests honest", "Inconsistent outcomes and timing changes, compared within the same environment."],
  environment: ["MAKE THE MEASUREMENT REPEATABLE", "Context behind the numbers", "Runner identity, build configuration, and the limits of this snapshot."],
};
let data = null;
let repository = "";
let environment = "";
let view = "overview";
let query = "";
let statusFilter = "";
let toastTimer;
const $ = (id) => document.getElementById(id);
const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]));
const icon = (name, size = 16) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name] || paths.overview}</svg>`;
const ms = (value) => Number.isFinite(value) ? value.toLocaleString(undefined, {maximumFractionDigits: 2}) : "—";
const short = (value) => String(value || "").slice(0, 7);
const repoName = (value) => String(value).split("/").filter(Boolean).pop() || "Repository";
const date = (value) => new Date(value).toLocaleString(undefined, {month:"short", day:"numeric", hour:"2-digit", minute:"2-digit"});
const median = (values) => { const sorted = [...values].sort((a,b) => a-b); const i = Math.floor(sorted.length/2); return sorted.length ? (sorted.length%2 ? sorted[i] : (sorted[i-1]+sorted[i])/2) : null; };
const badge = (value) => `<span class="badge ${escape(value.toLowerCase())}"><span class="status-dot"></span>${escape(value)}</span>`;
const empty = (title, description) => `<div class="panel empty-state">${icon("coverage",32)}<h2>${escape(title)}</h2><p>${escape(description)}</p><button class="button secondary" data-action="guide">${icon("terminal")}View CLI commands</button></div>`;

function scopedRuns() {
  return data.runs.filter((run) => run.repo_id === repository && (!environment || run.env_key === environment));
}

function scopedFindings(items) {
  return items.filter((item) => item.repo_id === repository && (!environment || item.env_key === environment));
}

function latestSnapshot() {
  const buildKeys = new Set(scopedRuns().map((run) => run.build_key));
  return data.snapshots.find((item) => item.repo_id === repository && (!environment || buildKeys.has(item.build_key)));
}

function metrics() {
  const runs = scopedRuns();
  const latest = runs[0];
  const current = latest ? data.executions.filter((item) => item.run_id === latest.run_id) : [];
  const passed = current.filter((item) => item.status === "PASS").length;
  const flakes = scopedFindings(data.flakes);
  const cards = [
    ["Measured runs", runs.length, "", "runs", "Retained in this snapshot"],
    ["Latest test outcomes", latest ? `${passed}<span class="metric-unit">/ ${current.length}</span>` : "—", "", "check", latest ? `${latest.status} · ${current.filter((item)=>item.status==='SKIPPED').length} skipped` : "No measured executions"],
    ["Median run time", ms(median(runs.map((run) => run.wall_ms))), "ms", "clock", environment ? "Matched environment · execution only" : "All displayed environments · descriptive"],
    ["Suspected flakes", flakes.length, "", "analytics", "Mixed outcomes · investigate before quarantine"],
  ];
  return `<div class="metrics">${cards.map(([label,value,unit,name,note]) => `<article class="metric"><div class="metric-top"><span>${label}</span><span class="metric-icon">${icon(name,14)}</span></div><div class="metric-value">${value}${unit ? `<span class="metric-unit">${unit}</span>` : ""}</div><div class="metric-bottom">${escape(note)}</div></article>`).join("")}</div>`;
}

function timelinePlot(runs, width) {
  const height=185, left=36, right=23, top=17, bottom=30;
  const maximum=Math.max(...runs.map((run)=>run.wall_ms),1)*1.15;
  const point=(run,i)=>[left+(runs.length===1 ? (width-left-right)/2 : i/(runs.length-1)*(width-left-right)),top+(1-run.wall_ms/maximum)*(height-top-bottom)];
  const points=runs.map(point);
  const line=points.map(([x,y],i)=>`${i?"L":"M"}${x.toFixed(2)},${y.toFixed(2)}`).join(" ");
  const area=`${line} L${points.at(-1)[0]},${height-bottom} L${points[0][0]},${height-bottom} Z`;
  const grid=[0,.5,1].map((n)=>{const y=top+(1-n)*(height-top-bottom);return `<line x1="${left}" x2="${width-right}" y1="${y}" y2="${y}" class="chart-grid"/><text x="${left-9}" y="${y+3}" text-anchor="end">${Math.round(n*maximum)}</text>`;}).join("");
  const labels=runs.map((run,i)=>i===0 || i===runs.length-1 || i===Math.floor(runs.length/2) ? `<text x="${points[i][0]}" y="${height-7}" text-anchor="middle">${escape(short(run.run_id))}</text>` : "").join("");
  const dots=runs.map((run,i)=>`<circle cx="${points[i][0]}" cy="${points[i][1]}" r="3" fill="${run.status==='PASS'?'var(--accent)':'var(--red)'}" stroke="var(--panel)" stroke-width="2"><title>${escape(`${short(run.run_id)} · ${run.status} · ${ms(run.wall_ms)} ms`)}</title></circle>`).join("");
  return `<svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" role="img" aria-label="Measured execution time for the most recent runs"><defs><linearGradient id="chart-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#f58a45" stop-opacity=".2"/><stop offset="100%" stop-color="#f58a45" stop-opacity="0"/></linearGradient></defs>${grid}<path d="${area}" fill="url(#chart-fill)"/><path d="${line}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round"/>${dots}${labels}</svg>`;
}

function refreshChart() {
  const chart=$("history-chart");
  if(!chart || !data)return;
  chart.innerHTML=timelinePlot(scopedRuns().slice(0,14).reverse(),Math.max(220,chart.clientWidth-26));
}

function timeline() {
  const runs=scopedRuns().slice(0,14);
  if(!runs.length)return empty("No run history","Collect a test run to see its measured wall time here.");
  return `<section class="panel"><div class="panel-head"><h2>Execution time</h2><span class="pill">Last ${runs.length} runs</span></div><p class="panel-sub">Wall time · chronological runs, labelled by ID</p><div class="chart-top"><div class="chart-stat">${ms(median(runs.map((run)=>run.wall_ms)))}<small>ms median</small></div><div class="chart-legend"><span><i class="legend-dot"></i>Measured run</span></div></div><div class="chart" id="history-chart"></div><div class="chart-caption"><span>Build and coverage indexing excluded</span><a class="text-link" href="#runs">Inspect runs ${icon("arrow",12)}</a></div></section>`;
}

function impactCard() {
  const selectedRun = scopedRuns().find((run)=>run.selection);
  const plan = selectedRun?.selection;
  const selected = plan ? plan.selected.length : null;
  const total = plan?.total_suites;
  const skipped = total ? (total-selected)/total : 0;
  const snapshot = latestSnapshot();
  return `<section class="panel"><div class="panel-head"><h2>Change-aware testing</h2><span class="pill orange">${plan ? (plan.full ? "Full fallback":"File coverage") : "No selection yet"}</span></div><p class="panel-sub">Selection is explained, never assumed.</p><div class="impact-body"><div class="impact-visual"><div class="donut"><svg viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="39" fill="none" stroke="var(--soft)" stroke-width="8"/>${skipped>0 ? `<circle cx="50" cy="50" r="39" fill="none" stroke="var(--accent)" stroke-width="8" stroke-dasharray="${skipped*245} 245" stroke-linecap="round"/>` : ""}</svg><div class="donut-label">${plan ? Math.round(skipped*100)+"%":"—"}<small>suites omitted</small></div></div><div class="impact-copy"><h3>${plan ? `${selected} of ${total} suites selected` : "Awaiting a code change"}</h3><p>${plan ? `Base ${escape(short(plan.base))} → ${escape(short(plan.head))}` : "Index coverage, then compare revisions."}</p><a class="text-link" href="#impact">See selection details ${icon("arrow",12)}</a></div></div><div class="mini-stat"><span>Coverage snapshot</span><span class="mono">${snapshot ? escape(short(snapshot.commit_sha)) : "Not indexed"}</span></div><div class="mini-stat"><span>Selection level</span><span>Source file</span></div><div class="safety-note">${icon("shield",13)}<span>Headers, configuration, and unmapped changes trigger a full run.</span></div></div></section>`;
}

function runTable(limit) {
  let runs = scopedRuns().filter((run)=>(!statusFilter || run.status===statusFilter) && `${run.commit_sha} ${run.run_id} ${run.branch} ${run.status}`.toLowerCase().includes(query.toLowerCase()));
  const total = runs.length;
  runs = runs.slice(0, limit || 100);
  const body = runs.map((run)=>{
    const processes = data.processes.filter((item)=>item.run_id===run.run_id);
    return `<tr data-run="${escape(run.run_id)}" tabindex="0" role="button" aria-label="Inspect run ${escape(short(run.run_id))}"><td><div class="run-name">Run ${escape(short(run.run_id))}</div><div class="run-sub">${run.selection ? "Selected suites":"Full collection"}</div></td><td>${badge(run.status)}</td><td><span class="mono commit">${escape(short(run.commit_sha))}</span></td><td>${escape(run.branch)}</td><td>${processes.length}<span class="muted"> suites</span></td><td class="mono">${ms(run.wall_ms)} <span class="muted">ms</span></td><td class="muted">${escape(date(run.started_at))}</td><td class="row-arrow">${icon("arrow",12)}</td></tr>`;
  }).join("");
  return `<section class="panel table-panel"><div class="table-toolbar"><h2>${limit ? "Recent test runs":"Test runs"}<small>${total} results</small></h2><div class="table-tools"><label class="search-wrap">${icon("search",13)}<input id="run-search" placeholder="Search runs…" aria-label="Search runs" value="${escape(query)}"></label><select class="filter-select" id="status-filter" aria-label="Filter by status">${["","PASS","FAIL","ERROR"].map((value)=>`<option value="${value}" ${value===statusFilter?"selected":""}>${value || "All statuses"}</option>`).join("")}</select></div></div><div class="table-scroll"><table><thead><tr><th>RUN</th><th>STATUS</th><th>COMMIT</th><th>BRANCH</th><th>EXECUTED</th><th>WALL TIME</th><th>STARTED</th><th></th></tr></thead><tbody>${body || '<tr><td colspan="8">No matching measured runs.</td></tr>'}</tbody></table></div><div class="table-foot"><span>Showing ${runs.length} of ${total} runs · newest first</span>${limit ? '<a href="#runs" class="text-link">View all runs →</a>' : "<span>Open a run to inspect its evidence</span>"}</div></section>`;
}

function insights() {
  const snapshot = latestSnapshot();
  const files = snapshot ? new Set(data.coverage.filter((c)=>c.snapshot_id===snapshot.snapshot_id).map((c)=>c.source_file)).size : 0;
  const changes = scopedFindings(data.timings).filter((item)=>item.flagged).length;
  const cards = [
    ["coverage",`${files} files mapped`,"Executed lines are linked to their test suites.","coverage"],
    ["analytics",`${changes} timing warnings`,"20 baseline runs compared with 5 recent runs.","analytics"],
    ["shield","Conservative by default","Uncertain selection falls back to the full suite.","impact"],
  ];
  return `<div class="insight-strip">${cards.map(([name,title,copy,target])=>`<a class="insight" href="#${target}"><span class="insight-icon">${icon(name,16)}</span><div><h3>${escape(title)}</h3><p>${escape(copy)}</p></div></a>`).join("")}</div>`;
}

function sectionHeading(number, title, note) {
  return `<div class="section-heading"><h2><span class="section-number">${number}</span>${title}</h2><p>${note}</p></div>`;
}

function windowChrome(title) {
  return `<div class="window-chrome"><i class="window-dot"></i><i class="window-dot"></i><i class="window-dot"></i><span class="window-title">${escape(title)}</span></div>`;
}

function evidenceCards() {
  const snapshot = latestSnapshot();
  const files = new Map();
  data.coverage.filter((item)=>item.snapshot_id===snapshot?.snapshot_id && item.source_file.startsWith("src/")).forEach((item)=>{
    if(!files.has(item.source_file)) files.set(item.source_file,new Set());
    files.get(item.source_file).add(item.suite);
  });
  const mapped = [...files.entries()].slice(0,3);
  const mapping = mapped.map(([file,suites])=>`<div class="map-preview-row"><span class="map-preview-file">${escape(file)}</span><span class="map-connector"></span><span class="map-preview-suite" title="${escape([...suites].join(', '))}">${suites.size} ${suites.size===1?'suite':'suites'}</span></div>`).join("");
  const latest = scopedRuns()[0];
  const tests = latest ? data.executions.filter((item)=>item.run_id===latest.run_id) : [];
  const suites = latest ? data.processes.filter((item)=>item.run_id===latest.run_id).length : 0;
  const preview = latest ? `<div class="run-preview-heading"><span>Run ${escape(short(latest.run_id))}</span>${badge(latest.status)}</div><div class="run-preview-code">commit <strong>${escape(short(latest.commit_sha))}</strong><br>suites <strong>${suites}</strong> &nbsp; tests <strong>${tests.length}</strong><br>wall &nbsp; <strong>${ms(latest.wall_ms)} ms</strong></div><div class="run-preview-footer">${icon("check",11)} Original process logs retained</div>` : '<div class="run-preview-code">No recorded execution.</div>';
  return `<div class="showcase-grid"><a href="#coverage" class="showcase-card"><div class="showcase-media"><span class="showcase-index">01</span><div class="mini-window">${windowChrome("coverage / source-to-suite map")}<div class="map-preview">${mapping || '<p>No source coverage indexed.</p>'}</div></div></div><div class="showcase-content"><div class="showcase-kicker">FOLLOW THE COVERAGE</div><h3>From a source file<br>to the tests that touch it.</h3><p>Explore observed coverage and see which suites executed each file at the indexed revision.</p><div class="showcase-bottom"><span>Source files · suite links · executed lines</span><span>Open map ${icon("arrow",12)}</span></div></div></a><a href="#runs" class="showcase-card" ${latest?`data-run="${escape(latest.run_id)}"`:''}><div class="showcase-media"><span class="showcase-index">02</span><div class="mini-window">${windowChrome("runs / measured execution")}<div class="run-preview">${preview}</div></div></div><div class="showcase-content"><div class="showcase-kicker">LOOK PAST THE STATUS</div><h3>Every outcome.<br>The evidence behind it.</h3><p>Inspect individual assertions, execution timings, process errors, and the original output.</p><div class="showcase-bottom"><span>Test outcomes · raw logs · metadata</span><span>Inspect run ${icon("arrow",12)}</span></div></div></a></div>`;
}

function overheadNote(eligible) {
  const recorded = eligible.filter((item)=>Number.isFinite(item.selection_ms) && Number.isFinite(item.automated?.wall_ms));
  if(!recorded.length) return "";
  const selection = median(recorded.map((item)=>item.selection_ms));
  const combined = median(recorded.map((item)=>item.selection_ms+item.automated.wall_ms));
  return `<div class="overhead-callout">${icon("clock",18)}<div><strong>Execution time is one part of the cost.</strong><p>Recorded selection: ${ms(selection)} ms median. Selection + selected execution: ${ms(combined)} ms median. Shared builds, storage, and coverage indexing are excluded.</p></div></div>`;
}

function table(headers, body) {
  return `<div class="table-scroll"><table><thead><tr>${headers.map((value)=>`<th>${escape(value)}</th>`).join("")}</tr></thead><tbody>${body || `<tr><td colspan="${headers.length}">No matching records.</td></tr>`}</tbody></table></div>`;
}

function coverageView() {
  const snapshot = latestSnapshot();
  if (!snapshot) return empty("No coverage snapshot", "Run index-coverage on a clean, passing base revision with a Clang coverage build.");
  const grouped = new Map();
  data.coverage.filter((item)=>item.snapshot_id===snapshot.snapshot_id).forEach((item)=>{
    if (!grouped.has(item.source_file)) grouped.set(item.source_file,[]);
    grouped.get(item.source_file).push(item);
  });
  const entries = [...grouped.entries()];
  const maximum = Math.max(...entries.map(([,items])=>items.reduce((sum,item)=>sum+item.lines,0)),1);
  const body = entries.map(([file,items])=>{
    const links=items.reduce((sum,item)=>sum+item.lines,0);
    return `<tr><td class="mono">${escape(file)}</td><td>${items.length}</td><td>${links}</td><td><div class="coverage-bar"><span style="width:${links/maximum*100}%"></span></div></td><td>${items.map((item)=>`<span class="badge" title="${escape(item.binary)}">${escape(item.suite)}</span>`).join(" ")}</td></tr>`;
  }).join("");
  return `<div class="notice">Snapshot <span class="mono">${escape(short(snapshot.commit_sha))}</span> · ${escape(date(snapshot.created_at))}. Counts below are executed line-to-suite links, not a coverage percentage.</div><section class="panel table-panel"><div class="table-toolbar"><h2>Observed source coverage <small>${entries.length} files</small></h2><span class="pill green">Complete snapshot</span></div>${table(["SOURCE FILE","SUITE LINKS","LINE–SUITE LINKS","RELATIVE LINKS","TEST SUITES"],body)}</section><p class="section-note">A line executed by two suites contributes two links. Unexecuted files are not included. Selection checks the exact base commit, build identity, and suite inventory.</p>`;
}

function benchmarkView() {
  const benchmark = data.benchmark;
  if (!benchmark) return empty("No benchmark attached", "Run benchmarks/mutate_eval.py and pass its results.json to analyze --benchmark. Unmeasured speedups are not displayed.");
  const names = [["full","Full suite"],["manual","Manual map"],["automated","TestScope"]];
  const results = benchmark.results || [];
  const eligible = results.filter((item)=>item.full?.status === "FAIL");
  const medians = names.map(([key])=>median(eligible.filter((item)=>item[key]).map((item)=>item[key].wall_ms)));
  const maximum = Math.max(...medians.filter(Number.isFinite),1);
  const bars = names.map(([key,label],i)=>`<div class="benchmark-row"><span>${label}</span><div class="benchmark-track"><div class="benchmark-fill" style="width:${(medians[i]||0)/maximum*100}%"></div></div><strong>${ms(medians[i])} ms</strong></div>`).join("");
  const body = results.map((item)=>`<tr><td class="run-name">${escape(item.name)}</td><td><span class="badge">${escape(item.category)}</span></td>${names.map(([key])=>`<td>${item[key] ? badge(item[key].status) : '<span class="muted">Not executed</span>'}</td>`).join("")}<td>${item.plan?.full ? '<span class="pill orange">Full fallback</span>' : `${item.plan?.selected?.length ?? "—"} suites`}</td></tr>`).join("");
  const recall = names.map(([key,label])=>{ const detected=eligible.filter((item)=>item[key]?.status==='FAIL').length;return `<div class="mini-stat"><span>${label} detection</span><span>${detected} / ${eligible.length}</span></div>`; }).join("");
  return `<div class="grid-main"><section class="panel"><div class="panel-head"><h2>Mutation execution time</h2><span class="pill">Measured · ${eligible.length} mutations</span></div><p class="panel-sub">Median test wall time · same worker count · indexing and builds excluded</p><div class="benchmark-bars">${bars}</div><div class="chart-caption">Artificial mutations in the included C++ fixture. Not production failure data.</div></section><section class="panel"><div class="panel-head"><h2>Detection retained</h2><span class="pill orange">Relative recall</span></div><div class="impact-body">${recall}<div class="safety-note">${icon("shield",13)}<span>Only mutations detected by the full suite enter the recall denominator.</span></div></div></section></div>${overheadNote(eligible)}<section class="panel table-panel"><div class="table-toolbar"><h2>Mutation ledger <small>${results.length} attempted</small></h2><button class="text-link" data-action="download-benchmark">Download raw benchmark ${icon("download",12)}</button></div>${table(["MUTATION","CATEGORY","FULL","MANUAL","TESTSCOPE","SELECTION"],body)}</section>`;
}

function impactView() {
  const run = scopedRuns().find((item)=>item.selection);
  const plan = run?.selection;
  let selection = empty("No selection recorded", "Use select --base <indexed-commit> --execute to retain the selected suites and their explanations.");
  if (plan) {
    const reasons = plan.selected.map((item)=>`<li><span class="mono">${escape(item.suite)}.*</span><small>${escape(item.binary)} · ${escape(item.reasons?.join("; ") || plan.reasons.join("; "))}</small></li>`).join("");
    selection = `<div class="grid-main"><section class="panel"><div class="panel-head"><h2>Latest recorded selection</h2><span class="pill ${plan.full?'orange':'green'}">${plan.full?'Full fallback':'File coverage'}</span></div><p class="panel-sub">${escape(short(plan.base))} → ${escape(short(plan.head))} · ${plan.selected.length} / ${plan.total_suites} suites</p><ul class="reason-list">${reasons}</ul></section><section class="panel detail-block"><h3>Changed files</h3>${plan.changed_files.map((item)=>`<div class="kv"><span>${escape(item.status)}</span><span class="mono">${escape(item.path)}</span></div>`).join("")}<p class="section-note" style="margin-top:15px">${escape(plan.reasons.join(" "))}</p><button class="button secondary" data-action="selection">${icon("copy",13)}Inspect selection JSON</button></section></div>`;
  }
  return selection + benchmarkView();
}

function analyticsView() {
  const flakes = scopedFindings(data.flakes);
  const timings = scopedFindings(data.timings);
  const flakyBody = flakes.map((item)=>`<tr><td class="mono">${escape(item.suite)}.${escape(item.name)}</td><td><span class="commit mono">${escape(short(item.commit_sha))}</span></td><td>${item.failures} / ${item.executions}</td><td>${(item.failure_rate*100).toFixed(1)}%</td><td><span class="pill orange">Investigate</span></td></tr>`).join("");
  const timingBody = timings.map((item)=>`<tr><td class="mono">${escape(item.suite)}.${escape(item.name)}</td><td>${ms(item.baseline_ms)} ms</td><td>${ms(item.recent_ms)} ms</td><td class="${item.delta_ms>=5?'orange':'muted'}">${ms(item.delta_ms)} ms</td><td>${item.p_value===null?'Not evaluated':item.p_value.toPrecision(3)}</td><td>${item.flagged?'<span class="pill orange">Warning</span>':'<span class="pill green">Within thresholds</span>'}</td></tr>`).join("");
  return `<div class="notice">Mixed PASS and FAIL outcomes are evidence to investigate. No tests are automatically quarantined, retried away, or removed from the merge gate.</div><section class="panel table-panel"><div class="table-toolbar"><h2>Suspected flaky tests <small>${flakes.length} groups</small></h2><span class="pill">Same commit, binary, build, and runner</span></div>${table(["TEST","COMMIT","FAILURES / RUNS","FAILURE RATE","ACTION"],flakyBody)}</section><section class="panel table-panel"><div class="table-toolbar"><h2>Timing comparison <small>${timings.length} eligible tests</small></h2><span class="pill">20 baseline + 5 recent</span></div>${table(["TEST","BASELINE MEDIAN","RECENT MEDIAN","CHANGE","P-VALUE","RESULT"],timingBody)}<div class="table-foot">Warnings require at least 20% and 5 ms slowdown. With SciPy installed, p &lt; 0.01 is also required.</div></section><p class="section-note">Only successful tests from full collections enter timing comparisons. Builds, runner identity, worker count, and compiler information must match. These warnings do not correct for multiple comparisons or prove a code change caused a slowdown.</p>`;
}

function environmentView() {
  const run = scopedRuns()[0];
  if (!run) return empty("No environment recorded", "Collect a run to capture CPU, compiler, build, and runner information.");
  const env = run.environment;
  const block = (title, items) => `<section class="panel detail-block"><h3>${title}</h3>${items.map(([key,value])=>`<div class="kv"><span>${escape(key)}</span><span class="mono">${escape(value ?? "Not recorded")}</span></div>`).join("")}</section>`;
  const compiler = env.build?.compiler_version || "Not recorded";
  return `<div class="detail-grid">${block("Runner",[["Identity",env.runner],["Operating system",env.os],["CPU",env.cpu],["Architecture",env.architecture],["Logical CPUs",env.logical_cpus],["Cgroup CPU quota",env.cpu_quota],["Python",env.python]])}${block("Build & collection",[["Compiler",compiler],["Build type",env.build?.CMAKE_BUILD_TYPE],["Workers",run.workers],["Build key",short(run.build_key)],["Environment key",short(run.env_key)],["Commit",short(run.commit_sha)],["Collection",run.selection ? "Selected suites":"Full suite"]])}</div><section class="panel code-card"><h3>Recorded environment</h3><p>This is the metadata captured during collection, not an inferred hardware specification.</p><pre>${escape(JSON.stringify(env,null,2))}</pre><button class="button secondary" data-action="environment">${icon("copy",13)}Inspect environment JSON</button></section><div class="notice">Version 0.1 supports CMake builds and explicitly supplied GoogleTest binaries. Coverage is configuration-specific. Headers use full-suite fallback. Historical coverage cannot guarantee every future dependency is represented.</div>`;
}

function render() {
  if (!data) return;
  view = Object.hasOwn(views,location.hash.slice(1)) ? location.hash.slice(1) : "overview";
  const [eyebrow,title,description] = views[view];
  $("eyebrow").textContent=eyebrow;
  const lines=title.split("\n");
  $("page-title").innerHTML=lines.length>1 ? `${escape(lines[0])}<br><span class="accent-title">${escape(lines[1])}</span>` : escape(title)+"<span>.</span>";
  $("page-description").textContent=description;
  $("view-crumb").textContent=({analytics:"Test health",impact:"Impact analysis",coverage:"Coverage map",runs:"Test runs",environment:"Environment",overview:"Overview"})[view];
  $("navigation").querySelectorAll("a[data-view]").forEach((link)=>{link.classList.toggle("active",link.dataset.view===view); if(link.dataset.view===view) link.setAttribute("aria-current","page"); else link.removeAttribute("aria-current");});
  const runs=scopedRuns();
  $("run-count").textContent=runs.length;
  $("scope-note").textContent=`${runs.length} measured runs · generated ${date(data.generated_at)}`;
  const renderers={overview:()=>metrics()+sectionHeading("01","Execution & impact","The latest runs, with context.")+`<div class="grid-main">${timeline()}${impactCard()}</div>`+sectionHeading("02","Follow the evidence","A closer look at your test suite.")+evidenceCards()+runTable(5)+insights(),runs:()=>metrics()+runTable(),coverage:coverageView,impact:impactView,analytics:analyticsView,environment:environmentView};
  $("view-content").innerHTML=renderers[view]();
  refreshChart();
  const search=$("run-search");
  if(search) search.addEventListener("input",()=>{const caret=search.selectionStart;query=search.value;render();$("run-search").focus();$("run-search").setSelectionRange(caret,caret);});
  $("status-filter")?.addEventListener("change",(event)=>{statusFilter=event.target.value;render();});
}

function populateScope() {
  const repos=[...new Set([...data.runs,...data.snapshots].map((item)=>item.repo_id))];
  repository=repos.includes(repository)?repository:repos[0] || "";
  $("repository").innerHTML=repos.length?repos.map((repo)=>`<option value="${escape(repo)}" ${repo===repository?'selected':''}>${escape(repoName(repo))}</option>`).join(""):'<option value="">No repositories</option>';
  const runs=data.runs.filter((run)=>run.repo_id===repository);
  const environments=[...new Map(runs.map((run)=>[run.env_key,run.environment])).entries()];
  environment=environments.some(([key])=>key===environment)?environment:environments[0]?.[0] || "";
  $("environment").innerHTML='<option value="">All environments</option>'+environments.map(([key,env])=>`<option value="${escape(key)}" ${key===environment?'selected':''}>${escape(env.runner)} · ${escape(env.build?.CMAKE_BUILD_TYPE || "Build")} · ${escape(short(key))}</option>`).join("");
  $("environment").value=environment;
  $("repo-crumb").textContent=repoName(repository);
  $("scope-repo").textContent=repoName(repository);
  $("snapshot-date").textContent=date(data.generated_at);
  const benchmark=data.benchmark;
  const baseline=data.runs.filter((run)=>run.repo_id===repository && run.commit_sha===benchmark?.base && !run.selection);
  $("provenance").hidden=!benchmark || baseline.length===0;
  $("provenance").className="provenance";
  $("provenance").innerHTML=benchmark && baseline.length ? `${icon("terminal",14)}<span><strong>Measured mutation benchmark.</strong> Failures are deliberate fault injections in the included C++ fixture. ${baseline.filter((run)=>run.status==='PASS').length} of ${baseline.length} unmodified baseline runs passed.</span><a class="text-link" href="#impact">Inspect evidence ${icon("arrow",12)}</a>` : "";
  render();
}

function validateSnapshot(value) {
  if (!value || value.schema_version!==1) throw new Error("Expected a TestScope schema version 1 snapshot.");
  for(const key of ["runs","processes","executions","snapshots","coverage","flakes","timings"]) {
    if(!Array.isArray(value[key])) throw new Error(`Missing or invalid ${key} array.`);
  }
  for(const run of value.runs) {
    if(typeof run.repo_id!=="string" || typeof run.run_id!=="string" || !Number.isFinite(run.wall_ms) || run.wall_ms<0 || !run.environment || !Number.isFinite(Date.parse(run.started_at))) throw new Error("Invalid run record.");
    validateOutcome(run);
    if(run.selection) validatePlan(run.selection);
  }
  for(const item of value.processes) {
    validateOutcome(item);
    if(!Number.isInteger(item.id) || typeof item.run_id!=="string" || typeof item.stdout!=="string" || typeof item.stderr!=="string") throw new Error("Invalid process record.");
  }
  for(const item of value.executions) {
    if(!Number.isInteger(item.process_id) || typeof item.suite!=="string" || typeof item.name!=="string" || !Number.isFinite(item.duration_ms) || item.duration_ms<0 || !["PASS","FAIL","SKIPPED"].includes(item.status)) throw new Error("Invalid test execution.");
  }
  for(const item of value.coverage) {
    if(typeof item.snapshot_id!=="string" || typeof item.source_file!=="string" || !Number.isInteger(item.lines) || item.lines<1) throw new Error("Invalid coverage record.");
  }
  for(const item of value.flakes) {
    if(!Number.isInteger(item.failures) || !Number.isInteger(item.executions) || !Number.isFinite(item.failure_rate)) throw new Error("Invalid flake finding.");
  }
  for(const item of value.timings) {
    if(![item.baseline_ms,item.recent_ms,item.delta_ms].every(Number.isFinite) || (item.p_value!==null && !Number.isFinite(item.p_value))) throw new Error("Invalid timing finding.");
  }
  if(value.benchmark) {
    if(!Array.isArray(value.benchmark.results)) throw new Error("Invalid benchmark ledger.");
    for(const result of value.benchmark.results) {
      for(const key of ["full","manual","automated"]) if(result[key]) validateOutcome(result[key]);
      if(result.plan) validatePlan(result.plan);
    }
  }
  if(!Number.isFinite(Date.parse(value.generated_at))) throw new Error("Invalid snapshot date.");
  return value;
}

function validateOutcome(item) {
  if(!["PASS","FAIL","ERROR","TIMEOUT"].includes(item.status) || !Number.isFinite(item.wall_ms) || item.wall_ms<0) throw new Error("Invalid process or run outcome.");
}

function validatePlan(plan) {
  if(!Array.isArray(plan.selected) || !Array.isArray(plan.changed_files) || !Array.isArray(plan.reasons) || !plan.reasons.every((reason)=>typeof reason==="string") || !Number.isInteger(plan.total_suites) || plan.total_suites<plan.selected.length) throw new Error("Invalid selection plan.");
  for(const item of plan.selected) {
    if(typeof item.binary!=="string" || typeof item.suite!=="string" || (item.reasons && (!Array.isArray(item.reasons) || !item.reasons.every((reason)=>typeof reason==="string")))) throw new Error("Invalid selected suite.");
  }
}

function showModal(title, html) {
  $("modal-title").textContent=title;
  $("modal-body").innerHTML=html;
  if(!$("modal").open) $("modal").showModal();
}

function inspectRun(id) {
  const run=data.runs.find((item)=>item.run_id===id);
  if(!run) return;
  const processes=data.processes.filter((item)=>item.run_id===id);
  const details=processes.map((process)=>{
    const tests=data.executions.filter((item)=>item.process_id===process.id);
    return `<h3>${escape(process.suite)} ${badge(process.status)}</h3><p class="mono">${escape(process.binary)} · exit ${escape(process.exit_code ?? "not available")} · ${ms(process.wall_ms)} ms</p>${process.error?`<div class="notice">${escape(process.error)}</div>`:""}${table(["TEST","OUTCOME","DURATION"],tests.map((item)=>`<tr><td>${escape(item.name)}</td><td>${badge(item.status)}</td><td>${ms(item.duration_ms)} ms</td></tr>`).join(""))}<details><summary>Process output</summary><pre>${escape(process.stdout || "No standard output.")}</pre>${process.stderr?`<pre>${escape(process.stderr)}</pre>`:""}</details>`;
  }).join("");
  showModal(`Run ${short(id)}`,`<p>Commit <span class="mono">${escape(run.commit_sha)}</span> · ${escape(date(run.started_at))} · ${ms(run.wall_ms)} ms wall time</p>${details}`);
}

function guide() {
  const commands=[
    ["Collect results", "testscope collect --repo /path/to/repo --build-dir build-cov --binary build-cov/tests --workers 4 --db results.sqlite"],
    ["Index a clean, passing base", "testscope index-coverage --repo /path/to/repo --build-dir build-cov --binary build-cov/tests --db results.sqlite"],
    ["Select and execute at the changed revision", "testscope select --repo /path/to/repo --build-dir build-cov --binary build-cov/tests --base <indexed-base-sha> --head HEAD --db results.sqlite --execute"],
    ["Export this dashboard", "testscope analyze --db results.sqlite --out report.html --site docs"],
  ];
  showModal("CLI quick reference",`<p>Run these commands in your terminal. GitHub Pages displays exported results; it cannot execute a local C++ binary.</p>${commands.map(([title,command])=>`<h3>${title}</h3><pre>${escape(command)}</pre>`).join("")}<p>Compile coverage builds with Clang flags -fprofile-instr-generate -fcoverage-mapping. Use matching Clang, llvm-cov, and llvm-profdata major versions.</p>`);
}

function toast(message) {
  clearTimeout(toastTimer);
  $("toast").textContent=message;
  $("toast").hidden=false;
  toastTimer=setTimeout(()=>{$("toast").hidden=true;},4500);
}

function download(value, name) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:"application/json"}));
  const link=document.createElement("a");link.href=url;link.download=name;link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
  toast("Exported "+name);
}

async function load() {
  document.querySelectorAll("[data-icon]").forEach((element)=>{element.innerHTML=icon(element.dataset.icon);});
  try {document.body.classList.toggle("dark",localStorage.getItem("testscope-theme")!=="light");} catch {}
  $("theme").setAttribute("aria-pressed",document.body.classList.contains("dark"));
  $("repository").addEventListener("change",(event)=>{repository=event.target.value;environment="";query="";populateScope();});
  $("environment").addEventListener("change",(event)=>{environment=event.target.value;render();});
  $("theme").addEventListener("click",()=>{const dark=document.body.classList.toggle("dark");$("theme").setAttribute("aria-pressed",dark);try{localStorage.setItem("testscope-theme",dark?"dark":"light");}catch{}});
  $("guide").addEventListener("click",guide);
  $("help").addEventListener("click",()=>showModal("About this snapshot","<p>TestScope collects GoogleTest JSON and LLVM coverage, stores the evidence in SQLite, and exports this static dashboard.</p><p>Every displayed result comes from the attached snapshot. This is not a live CI connection. Imported data stays in your browser tab and is not uploaded.</p><p>Selection uses file-level coverage from an exact base revision. Unknown changes run the full suite. A smaller selection is not a guarantee of equivalent fault detection.</p>"));
  $("close-modal").addEventListener("click",()=>$("modal").close());
  $("modal").addEventListener("click",(event)=>{if(event.target===$("modal")) $("modal").close();});
  $("import").addEventListener("click",()=>$("import-file").click());
  $("export").addEventListener("click",()=>data?download(data,"testscope-snapshot.json"):toast("No snapshot loaded."));
  $("import-file").addEventListener("change",async(event)=>{
    const file=event.target.files[0];if(!file)return;
    const previous={data,repository,environment};
    try {if(file.size>30*1024*1024)throw new Error("Snapshot exceeds the 30 MB browser import limit."); const imported=validateSnapshot(JSON.parse(await file.text()));data=imported;repository="";environment="";populateScope();toast("Imported "+file.name);}catch(error){data=previous.data;repository=previous.repository;environment=previous.environment;if(data)populateScope();toast(error.message);}finally{event.target.value="";}
  });
  $("view-content").addEventListener("click",(event)=>{
    const row=event.target.closest("[data-run]");if(row){event.preventDefault();inspectRun(row.dataset.run);return;}
    const action=event.target.closest("[data-action]")?.dataset.action;
    if(action==="guide")guide();
    if(action==="download-benchmark")download(data.benchmark,"testscope-benchmark.json");
    if(action==="environment")showModal("Environment metadata",`<pre>${escape(JSON.stringify(scopedRuns()[0]?.environment,null,2))}</pre>`);
    if(action==="selection")showModal("Selection evidence",`<pre>${escape(JSON.stringify(scopedRuns().find((run)=>run.selection)?.selection,null,2))}</pre>`);
  });
  $("view-content").addEventListener("keydown",(event)=>{if((event.key==="Enter"||event.key===" ")&&event.target.matches("[data-run]")){event.preventDefault();inspectRun(event.target.dataset.run);}});
  window.addEventListener("hashchange",()=>{query="";statusFilter="";render();window.scrollTo({top:0,behavior:"auto"});});
  window.addEventListener("resize",refreshChart,{passive:true});
  try {
    const embedded=$("testscope-data");
    if(embedded)data=validateSnapshot(JSON.parse(embedded.textContent));
    else {const response=await fetch("./data.json",{cache:"no-store"});if(!response.ok)throw new Error(`Snapshot request returned HTTP ${response.status}.`);data=validateSnapshot(await response.json());}
    populateScope();
  } catch(error) {
    $("view-content").innerHTML=empty("Results are not available",`${error.message} Import a TestScope snapshot or serve the exported dashboard over HTTP.`);
  }
}

if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",load);else load();
