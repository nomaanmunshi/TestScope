import functools
import http.server
import json
import os
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright
from testscope.report import write_report


def navigate(page, view):
    page.locator(f'nav a[data-view="{view}"]').click()
    page.wait_for_function("view => document.querySelector(`nav a[data-view=\"${view}\"]`).getAttribute('aria-current') === 'page'",arg=view)


def main():
    root = Path(__file__).resolve().parents[1]
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root / "docs"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    checked = []
    with sync_playwright() as playwright, tempfile.TemporaryDirectory() as temporary:
        options = {"args": ["--no-sandbox"]}
        if os.environ.get("TESTSCOPE_BROWSER"):
            options["executable_path"] = os.environ["TESTSCOPE_BROWSER"]
        browser = playwright.chromium.launch(**options)
        page = browser.new_page(viewport={"width":1440,"height":1000})
        errors = []
        page.on("pageerror",lambda error: errors.append(str(error)))
        page.goto(f"http://127.0.0.1:{server.server_port}",wait_until="networkidle")
        page.locator(".metric").first.wait_for()
        for view in ("runs","impact","coverage","analytics","environment","overview"):
            navigate(page,view)
            assert page.locator(f'nav a[data-view="{view}"]').get_attribute("aria-current")=="page"
            assert page.locator("#view-content").inner_text()
            checked.append("view:"+view)
        navigate(page,"runs")
        page.get_by_label("Filter by status").select_option("PASS")
        assert page.locator("tbody tr[data-run]").count()>0
        assert all("PASS" in value for value in page.locator("tbody tr[data-run]").all_text_contents())
        page.get_by_label("Search runs").fill("no-such-run-identity")
        assert page.locator("tbody tr[data-run]").count()==0
        page.get_by_label("Search runs").fill("")
        page.locator("tbody tr[data-run]").first.press("Enter")
        assert page.locator("#modal").is_visible()
        assert "Process output" in page.locator("#modal-body").inner_text()
        page.get_by_label("Close dialog").click()
        checked.extend(["status-filter","search","keyboard-run-inspection"])
        assert "dark" in page.locator("body").get_attribute("class")
        page.get_by_label("Toggle color theme").click()
        assert "dark" not in page.locator("body").get_attribute("class")
        page.get_by_label("Toggle color theme").click()
        assert "dark" in page.locator("body").get_attribute("class")
        with page.expect_download() as downloaded:
            page.get_by_role("button",name="Export snapshot").click()
        export = Path(temporary)/"export.json"
        downloaded.value.save_as(export)
        snapshot=json.loads(export.read_text())
        assert snapshot["schema_version"]==1 and snapshot["runs"]
        page.locator("#import-file").set_input_files(export)
        page.wait_for_function("document.getElementById('toast').textContent.startsWith('Imported')")
        assert "Imported" in page.locator("#toast").inner_text()
        invalid=Path(temporary)/"invalid.json"
        invalid.write_text('{"schema_version":1}')
        page.locator("#import-file").set_input_files(invalid)
        page.wait_for_function("document.getElementById('toast').textContent.includes('Missing')")
        assert page.locator("tbody tr[data-run]").count()>0
        checked.extend(["theme-toggle","export-json","import-roundtrip","invalid-import-preserves-data"])
        navigate(page,"overview")
        assert page.locator(".showcase-card").count()==2
        page.locator(".showcase-card[data-run]").click()
        assert page.locator("#modal").is_visible()
        page.get_by_label("Close dialog").click()
        checked.append("evidence-card-inspection")
        for width in (390,768,1440):
            page.set_viewport_size({"width":width,"height":900})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"Horizontal overflow at {width}px"
            assert page.evaluate("document.fonts.check('16px Geist') && document.fonts.check('16px \"Space Grotesk\"')")
            checked.append(f"layout:{width}")
        offline_path=Path(temporary)/"report.html"
        write_report(snapshot,out=offline_path)
        offline=browser.new_page()
        offline.goto(offline_path.as_uri())
        offline.locator(".metric").first.wait_for()
        assert "Results are not available" not in offline.locator("#view-content").inner_text()
        checked.append("offline-html")
        navigate(page,"impact")
        assert "Recorded selection:" in page.locator(".overhead-callout").inner_text()
        checked.append("recorded-overhead-disclosure")
        assert not errors, errors
        print(json.dumps({"checks":checked,"count":len(checked),"javascript_errors":errors},indent=2))
        browser.close()
    server.shutdown()


if __name__ == "__main__":
    main()
