"""Actual Chrome test of the shared Global Intelligence workflow, with no outbound traffic."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from playwright.sync_api import expect, sync_playwright

from tests.test_app import running_server

EVENT = "exercise-port-congestion"


def run(target):
    with TemporaryDirectory() as directory, running_server(Path(directory) / "world.sqlite3") as server:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", args=["--disable-background-networking"])
            requests = []
            errors = []
            context = browser.new_context(viewport={"width":1440,"height":990}, reduced_motion="reduce",
                                          device_scale_factor=1.5)
            context.on("request", lambda request: requests.append(request.url))
            context.route("**/*", lambda route: route.continue_() if
                          route.request.url.startswith(server.origin + "/") else route.abort())
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))

            def goto(path, **query):
                response = page.goto(server.origin + path + ("?" + urlencode(query) if query else ""))
                assert response.ok, (path, response.status, page.locator("body").inner_text()[:200])

            goto("/world")
            expect(page.get_by_role("heading", name="Global overview")).to_be_visible()
            expect(page.locator("[data-geo-globe]")).to_have_attribute("data-geo-mode", "3d")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if target:
                page.screenshot(path=target / "global-overview.png", animations="disabled")
            page.get_by_label("Region", exact=True).select_option("africa-middle-east")
            page.get_by_role("button", name="Apply", exact=True).click()
            expect(page.get_by_label("Region", exact=True)).to_have_value("africa-middle-east")
            assert "Myanmar" not in page.locator(".linked-locations").inner_text()
            goto("/world")
            page.get_by_role("button", name="2D", exact=True).click()
            expect(page.locator("[data-geo-globe]")).to_have_attribute("data-geo-mode", "2d")
            page.get_by_role("link", name="Synthetic port backlog", exact=True).first.click()
            expect(page.get_by_role("region", name="Selected event")).to_contain_text("port backlog")
            goto("/world", tab="scenario", event=EVENT, model="port-congestion")
            expect(page.get_by_role("heading", name="Port congestion", exact=False)).to_be_visible()
            expect(page.get_by_text("Synthetic planning output", exact=False)).to_be_visible()
            page.get_by_label("Decision rationale").fill("Select the bounded port exercise option.")
            page.get_by_role("button", name="Submit scenario").click()
            expect(page.get_by_role("heading", name="Decision center", exact=True).first).to_be_visible()

            goto("/world", tab="decisions", event=EVENT, role="reviewer", cutoff="2025-04-20T13:00:00Z")
            page.get_by_label("Review note").fill("Confirm the documented exercise terms.")
            page.get_by_role("button", name="Record review").click()
            expect(page.get_by_text("Active simulated decision", exact=True)).to_be_visible()
            goto("/world", tab="decisions", event=EVENT, role="reviewer", cutoff="2025-05-01T00:00:00Z")
            page.get_by_label("Exercise observation").fill("7")
            page.get_by_label("Reason", exact=True).fill("Synthetic follow-up queue reading.")
            page.get_by_role("button", name="Record outcome").click()
            expect(page.get_by_text("Synthetic follow-up queue reading.", exact=False)).to_be_visible()
            earlier = page.request.get(server.origin + "/api/world?cutoff=2025-04-01T00:00:00Z").json()
            assert not earlier["decisions"] and all(item["access"] == "public" for item in earlier["entities"])

            goto("/world", tab="investigate", q="Which public infrastructure may be near the Myanmar earthquake?",
                 event="myanmar-earthquake-2025")
            expect(page.get_by_role("heading", name="AI Analyst")).to_be_visible()
            expect(page.locator(".world-answer h3").first).to_be_visible()
            page.get_by_label("Follow-up question").fill("What evidence supports this connection?")
            page.get_by_role("button", name="Investigate").click()
            expect(page.locator(".world-answer")).to_be_visible()
            if target:
                page.screenshot(path=target / "investigation.png", animations="disabled")

            mobile = context.new_page()
            mobile.set_viewport_size({"width":390,"height":844})
            mobile.goto(server.origin + "/world")
            expect(mobile.get_by_role("heading", name="Global overview")).to_be_visible()
            assert mobile.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if target:
                mobile.screenshot(path=target / "global-phone.png", animations="disabled")
            assert not errors, errors
            assert all(url.startswith(server.origin + "/") for url in requests)
            print(f"Chrome {browser.version}: world workflow passed; {len(requests)} scope-bound browser requests.")
            context.close()
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    run(args.screenshots)
