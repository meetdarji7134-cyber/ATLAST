"""Check the integrated Analyst V2 browser flow using a disposable local database."""

from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from playwright.sync_api import expect, sync_playwright

from tests.test_app import running_server


def run():
    with TemporaryDirectory() as directory, running_server(Path(directory) / "analyst.db") as server:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome")
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                origin = server.origin
                outbound, errors = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))

                def network(route):
                    if route.request.url.startswith(origin + "/"):
                        route.continue_()
                    else:
                        outbound.append(route.request.url)
                        route.abort()

                page.route("**/*", network)

                def ask(q, width=1440, hours=24):
                    page.set_viewport_size({"width": width, "height": 900})
                    response = page.goto(origin + "/investigate?" + urlencode({"hours": hours, "q": q}))
                    assert response.ok, (q, response.status)
                    expect(page.get_by_role("heading", name="Investigations", exact=True)).to_be_visible()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

                ask("What changes if downtime is six days?")
                expect(page.get_by_text("Modeled recommendation: hold the order", exact=False)).to_be_visible()
                page.locator("#investigation-q").fill("And if backup capacity falls by 50%?")
                with page.expect_navigation():
                    page.get_by_role("button", name="Investigate").click()
                expect(page.get_by_text("Inputs: 6 disruption days, 600 stock lots, 400 backup lots",
                                        exact=False)).to_be_visible()
                expect(page.get_by_text("Follow-up question", exact=True)).to_be_visible()
                ask("What if demand increases by 20 percent?", 390)
                expect(page.get_by_text("120 daily demand lots", exact=False)).to_be_visible()
                ask("What if Pacific Backup becomes unavailable?", 390)
                expect(page.get_by_text("The joint stress model recommends", exact=False)).to_be_visible()
                expect(page.get_by_text("Harbor Alternate:", exact=False)).to_be_visible()
                constrained = "What if the budget is $0 and the minimum order is 100 lots?"
                ask(constrained, 390)
                result = page.request.get(origin + "/api/investigate?" + urlencode(
                    {"hours": 24, "q": constrained})).json()
                assert result["calculation_trace"]["optimization_status"] == "infeasible", result
                expect(page.get_by_text(result["answer"], exact=False)).to_be_visible()
                ask("What did TSMC report at T+24h about tool recovery?", 390, 384)
                expect(page.get_by_role("article").get_by_text("Insufficient case evidence", exact=False)).to_be_visible()
                expect(page.get_by_text("Using the conservative T+24h snapshot", exact=False)).to_be_visible()
                assert "fully recovered" not in page.locator("main").inner_text()
                bad = page.request.get(origin + "/api/investigate?" + urlencode(
                    {"hours": 24, "thread": "altered", "q": "What happened?"}))
                assert bad.status == 400
                assert not errors and not outbound, (errors, outbound)
                print("Desktop and mobile Analyst browser checks passed with zero outbound requests.")
            finally:
                browser.close()


if __name__ == "__main__":
    run()
