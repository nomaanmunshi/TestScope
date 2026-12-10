import hashlib
import json
import shutil
from pathlib import Path


def markdown(data):
    runs = data["runs"]
    latest = runs[0] if runs else None
    lines = ["# TestScope results", "", f"Snapshot: {data['generated_at']}", ""]
    if latest:
        lines += [f"Latest run: **{latest['status']}**", "",
                  f"Commit: `{latest['commit_sha']}`", "",
                  f"Test execution wall time: {latest['wall_ms']:.2f} ms.", "",
                  f"Workers: {latest['workers']}.", ""]
        plan = latest["selection"]
        if plan:
            lines += [f"Selected {len(plan['selected'])} of {plan['total_suites']} suites.", "",
                      "Full-suite fallback: " + ("yes" if plan["full"] else "no") + ".", ""]
    else:
        lines += ["No measured runs are available.", ""]
    lines += [f"Suspected flaky test groups: {len(data['flakes'])}.", "",
              f"Timing warnings: {sum(item['flagged'] for item in data['timings'])}.", "",
              "Selection uses base-revision file coverage. Header, configuration, unknown, and "
              "unmapped changes run the full suite. Historical coverage cannot guarantee detection "
              "of every newly introduced dependency.", ""]
    return "\n".join(lines)


def write_report(data, out=None, site=None):
    assets = Path(__file__).with_name("web")
    encoded = json.dumps(data, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    written = []
    if out:
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        html = (assets / "index.html").read_text()
        html = html.replace('<link rel="stylesheet" href="./style.css">',
                            "<style>" + (assets / "style.css").read_text() + "</style>")
        html = html.replace('<script src="./app.js" defer></script>',
                            '<script id="testscope-data" type="application/json">' + encoded
                            + "</script><script>" + (assets / "app.js").read_text() + "</script>")
        out.write_text(html)
        out.with_suffix(".md").write_text(markdown(data))
        written.append(str(out.resolve()))
    if site:
        site = Path(site)
        site.mkdir(parents=True, exist_ok=True)
        html = (assets / "index.html").read_text()
        for name in ("style.css", "app.js"):
            shutil.copyfile(assets / name, site / name)
            digest = hashlib.sha256((assets / name).read_bytes()).hexdigest()[:12]
            html = html.replace(f'./{name}', f'./{name}?v={digest}')
        (site / "index.html").write_text(html)
        (site / "data.json").write_text(encoded)
        (site / ".nojekyll").touch()
        (site / "summary.md").write_text(markdown(data))
        written.append(str(site.resolve()))
    return written
