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
    page.wait_for_function(
        "view => document.querySelector(`nav a[data-view=\"${view}\"]`).getAttribute('aria-current') === 'page'",
        arg=view,
    )


def check_views(page):
    checked = []
    for view in ("runs", "impact", "coverage", "analytics", "environment", "overview"):
        navigate(page, view)
        assert page.locator("#view-content").inner_text()
        checked.append("view:" + view)
    return checked


def check_runs(page):
    navigate(page, "runs")
    rows = page.locator("tbody tr[data-run]")
    assert rows.count() == 20
    page.get_by_role("button", name="Show more runs").click()
    assert rows.count() == 40
    status = page.get_by_label("Filter by status")
    status.select_option("TIMEOUT")
    assert rows.count() == 0
    assert "No matching measured runs" in page.locator("tbody").inner_text()
    status.select_option("PASS")
    assert rows.count() > 0
    assert all("PASS" in value for value in rows.all_text_contents())
    page.get_by_label("Search runs").fill("no-such-run-identity")
    assert rows.count() == 0
    page.get_by_label("Search runs").fill("")
    rows.first.locator(".run-link").press("Enter")
    assert page.get_by_role("dialog", name="Run", exact=False).is_visible()
    assert "Process output" in page.locator("#modal-body").inner_text()
    page.keyboard.press("Escape")
    assert not page.locator("#modal").is_visible()
    assert page.locator(".run-link").first.evaluate("button => button === document.activeElement")
    return ["pagination", "timeout-filter", "status-filter", "search", "keyboard-run-inspection", "dialog-focus-return"]


def check_imports(page, temporary):
    with page.expect_download() as downloaded:
        page.get_by_role("button", name="Export snapshot").click()
    export = temporary / "export.json"
    downloaded.value.save_as(export)
    snapshot = json.loads(export.read_text())
    assert snapshot["schema_version"] == 1 and snapshot["runs"]
    page.get_by_label("Search runs").fill("no-such-run-identity")
    page.locator("#import-file").set_input_files(export)
    page.wait_for_function("document.getElementById('toast').textContent.startsWith('Imported')")
    assert page.get_by_label("Search runs").input_value() == ""
    assert page.get_by_label("Filter by status").input_value() == ""
    invalid = temporary / "invalid.json"
    invalid.write_text('{"schema_version":1}')
    page.locator("#import-file").set_input_files(invalid)
    page.wait_for_function("document.getElementById('toast').textContent.includes('Missing')")
    assert page.locator("tbody tr[data-run]").count() == 20
    return snapshot, ["export-json", "import-roundtrip", "import-resets-filters", "invalid-import-preserves-data"]


def check_layout(page):
    navigate(page, "overview")
    assert page.locator(".showcase-card").count() == 2
    page.locator(".showcase-card[data-run]").click()
    assert page.locator("#modal").is_visible()
    page.get_by_label("Close dialog").click()
    checked = ["evidence-card-inspection"]
    for width in (320, 390, 768, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        for theme in ("light", "dark"):
            page.get_by_label("Toggle color theme").click()
            assert ("dark" in page.locator("body").get_attribute("class")) == (theme == "dark")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"Overflow at {width}px"
            assert page.get_by_label("Repository", exact=True).is_visible()
            assert page.evaluate("document.fonts.check('16px Geist') && document.fonts.check('16px \"Space Grotesk\"')")
            checked.append(f"layout:{width}:{theme}")
        if width <= 760:
            page.get_by_role("button", name="CLI quick reference", exact=True).click()
            assert "cannot execute a local C++ binary" in page.locator("#modal-body").inner_text()
            page.keyboard.press("Escape")
            assert page.locator('nav a[data-view="coverage"]').evaluate("a => parseFloat(getComputedStyle(a).fontSize) >= 13")
            checked.append(f"mobile-controls:{width}")
    return checked


def check_scroll_regions(page):
    page.set_viewport_size({"width": 390, "height": 900})
    navigate(page, "coverage")
    region = page.get_by_role("region", name="Scrollable test data")
    region.focus()
    region.press("ArrowRight")
    page.wait_for_function("document.querySelector('.table-scroll').scrollLeft > 0")
    navigate(page, "environment")
    output = page.locator("#view-content pre")
    output.focus()
    output.press("ArrowDown")
    page.wait_for_function("document.querySelector('#view-content pre').scrollTop > 0")
    return ["keyboard-table-scroll", "keyboard-output-scroll"]


def check_offline(browser, snapshot, temporary):
    report = temporary / "report.html"
    write_report(snapshot, out=report)
    page = browser.new_page()
    page.goto(report.as_uri())
    page.locator(".metric").first.wait_for()
    assert "Results are not available" not in page.locator("#view-content").inner_text()
    assert page.evaluate("document.fonts.check('16px Geist')")
    page.close()
    return ["offline-html"]


def check_accessibility(page, axe_path):
    page.add_script_tag(path=axe_path)
    page.emulate_media(reduced_motion="reduce")
    inspected = []
    for width in (390, 1440):
        page.set_viewport_size({"width": width, "height": 1000})
        for theme in ("dark", "light"):
            if ("dark" in page.locator("body").get_attribute("class")) != (theme == "dark"):
                page.get_by_label("Toggle color theme").click()
            for view in ("overview", "runs", "impact", "coverage", "analytics", "environment"):
                navigate(page, view)
                violations = page.evaluate("""async () => {
                    const result = await axe.run(document, {
                        runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa']}
                    });
                    return result.violations.map(item => ({id: item.id, nodes: item.nodes.map(node => node.target)}));
                }""")
                assert not violations, {"width": width, "theme": theme, "view": view, "violations": violations}
                inspected.append(f"{view}:{width}:{theme}")
    return inspected


def main():
    root = Path(__file__).resolve().parents[1]
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root / "docs"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    errors = []
    with sync_playwright() as playwright, tempfile.TemporaryDirectory() as temporary:
        options = {"args": ["--no-sandbox"]}
        if os.environ.get("TESTSCOPE_BROWSER"):
            options["executable_path"] = os.environ["TESTSCOPE_BROWSER"]
        browser = playwright.chromium.launch(**options)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"http://127.0.0.1:{server.server_port}", wait_until="networkidle")
        page.locator(".metric").first.wait_for()
        assert "?v=" in page.locator("script[src]").get_attribute("src")
        assert "?v=" in page.locator('link[rel="stylesheet"]').get_attribute("href")
        checked = ["versioned-assets"] + check_views(page) + check_runs(page)
        snapshot, import_checks = check_imports(page, Path(temporary))
        checked += import_checks + check_layout(page) + check_scroll_regions(page)
        checked += check_offline(browser, snapshot, Path(temporary))
        navigate(page, "impact")
        assert "Recorded selection:" in page.locator(".overhead-callout").inner_text()
        checked.append("recorded-overhead-disclosure")
        page.set_viewport_size({"width": 640, "height": 450})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        checked.append("reflow:640")
        accessibility = check_accessibility(page, os.environ["TESTSCOPE_AXE"]) if os.environ.get("TESTSCOPE_AXE") else []
        assert not errors, errors
        print(json.dumps({"checks": checked, "count": len(checked), "accessibility_screens": accessibility, "javascript_errors": errors}, indent=2))
        browser.close()
    server.shutdown()


if __name__ == "__main__":
    main()
