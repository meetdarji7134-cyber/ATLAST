"""Optional real-browser smoke test, with the page locked to loopback traffic."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from engine import simulate
from tests.test_app import running_server


def run(screenshots, browser_channel):
    with TemporaryDirectory() as directory, sync_playwright() as playwright:
        path = Path(directory)
        with running_server(path / "browser.sqlite3") as server:
            browser = playwright.chromium.launch(
                channel=browser_channel, args=["--disable-background-networking"])
            context = browser.new_context(viewport={"width": 1440, "height": 1000},
                                          reduced_motion="reduce")
            requests = []
            failed = []
            download_urls = set()
            page_errors = []

            def only_loopback(route):
                if route.request.url.startswith(server.origin + "/"):
                    route.continue_()
                else:
                    route.abort()

            context.on("request", lambda request: requests.append(request.url))
            context.on("requestfailed", lambda request: failed.append((request.url, request.failure)))
            context.route("**/*", only_loopback)
            page = context.new_page()
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            page.goto(server.origin + "/manufacturing")
            expect(page.get_by_role("heading", name="Taiwan earthquake replay")).to_be_visible()
            page.keyboard.press("Tab")
            expect(page.get_by_role("link", name="Skip to case")).to_be_focused()
            expect(page.get_by_text("$63,000.00", exact=True)).to_be_visible()
            expect(page.get_by_text("800 lots", exact=True)).to_be_visible()
            expect(page.get_by_text("TSMC", exact=False)).to_have_count(0)

            def checkpoint(hour):
                page.get_by_role("navigation", name="Exercise checkpoints").get_by_role(
                    "link", name=f"T+{hour}h", exact=True).click()
                expect(page.locator(".clock-steps [aria-current=step]")).to_have_text(f"T+{hour}h")

            checkpoint(24)
            if screenshots:
                page.screenshot(path=screenshots / "desktop.png", animations="disabled")

            page.get_by_text("USGS • April 3 report", exact=True).click()
            expect(page.locator("#evidence-usgs-report")).to_have_attribute("open", "")
            expect(page.locator("#evidence-usgs-report")).to_contain_text("SHA-256")
            page.get_by_role("link", name="Fab B", exact=True).click()
            expect(page.get_by_text("Product · Chip Y")).to_be_visible()
            expect(page.get_by_text("Product · Chip X")).to_have_count(0)
            page.get_by_role("link", name="Fab A", exact=True).click()

            page.get_by_label("Proposal reason").fill("Model emergency backup for the fourteen-day case.")
            page.get_by_role("button", name="Save proposal").click()
            expect(page.get_by_role("status")).to_contain_text("proposal recorded")
            page.get_by_role("navigation", name="Demo persona").get_by_role("link", name="Reviewer").click()
            checkpoint(48)
            expect(page.get_by_role("button", name="Accept proposal")).to_be_disabled()
            expect(page.locator(".source-panel").get_by_text("Approval blocked")).to_be_visible()
            expect(page.get_by_text("$63,000.00", exact=True)).to_be_visible()
            for width in (320, 390, 768, 1440):
                page.set_viewport_size({"width": width, "height": 1000})
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), width
            if screenshots:
                mobile = context.new_page()
                mobile.set_viewport_size({"width": 390, "height": 844})
                mobile.goto(page.url)
                expect(mobile.get_by_text("Stale inputs", exact=True)).to_be_visible()
                mobile.screenshot(path=screenshots / "mobile.png", animations="disabled")
                mobile.locator(".source-panel").screenshot(path=screenshots / "mobile-source-health.png")
                mobile.close()
            page.get_by_label("Review reason").fill("Critical feed is stale at this checkpoint.")
            page.get_by_role("button", name="Reject proposal").click()
            expect(page.get_by_role("status")).to_contain_text("decision recorded")

            checkpoint(384)
            page.get_by_text("TSMC • April 18 call, p. 5", exact=True).click()
            expect(page.locator("#evidence-tsmc-call")).to_contain_text("fictional supplier")
            checkpoint(0)
            expect(page.get_by_text("No decisions at this site and cutoff.")).to_be_visible()
            expect(page.get_by_text("TSMC", exact=False)).to_have_count(0)

            checkpoint(384)
            page.get_by_role("navigation", name="Demo persona").get_by_role("link", name="Analyst").click()
            page.get_by_label("Assumed outage").fill("6")
            page.get_by_role("button", name="Run scenario").click()
            expect(page.get_by_text("Hold the order", exact=True)).to_be_visible()
            expect(page.get_by_text("0 lots", exact=True)).to_be_visible()
            page.get_by_label("Proposal reason").fill("Shorter assumed outage shifts the result to no order.")
            page.get_by_label("Supersede a decision").select_option(index=1)
            page.get_by_role("button", name="Save proposal").click()
            page.get_by_role("navigation", name="Demo persona").get_by_role("link", name="Reviewer").click()
            page.get_by_label("Review reason").fill("Reviewed the revised assumptions and fresh planning input.")
            page.get_by_role("button", name="Accept proposal").click()
            expect(page.get_by_role("status")).to_contain_text("decision recorded")

            with page.expect_download() as download:
                page.get_by_role("link", name="Export JSON").click()
            download_urls.add(download.value.url)
            payload = json.loads(download.value.path().read_text(encoding="utf-8"))
            assert payload["plan"] == simulate(days=6)
            accepted = next(item for item in payload["decisions"] if item["status"] == "accepted")
            assert accepted["snapshot"]["plan"] == simulate(**accepted["snapshot"]["inputs"])
            assert accepted["supersedes"]
            with page.expect_download() as download:
                page.locator(f"#decision-{accepted['id']}").get_by_role(
                    "link", name="Download recorded memo").click()
            download_urls.add(download.value.url)
            memo = download.value.path().read_text(encoding="utf-8")
            assert "SIMULATED DECISION MEMO" in memo and "Accepted" in memo and "Hold the order" in memo
            with page.expect_download() as download:
                page.get_by_role("link", name="Scenario memo").click()
            download_urls.add(download.value.url)
            assert "Unsubmitted scenario" in download.value.path().read_text(encoding="utf-8")

            page.get_by_role("navigation", name="Demo persona").get_by_role("link", name="Analyst").click()
            page.get_by_role("button", name="Preview fixture").click()
            expect(page.get_by_role("heading", name="Quarantined (10)")).to_be_visible()
            page.get_by_role("button", name="Confirm 2 accepted rows").click()
            expect(page.get_by_role("status")).to_contain_text("fixture confirmed")
            expect(page.get_by_role("link", name="Export accepted inventory CSV")).to_be_visible()
            assert requests and all(url.startswith(server.origin + "/") for url in requests), requests
            # A navigation hands an attachment off to Chrome's download manager.
            unexpected = [(url, error) for url, error in failed
                          if url not in download_urls or error != "net::ERR_ABORTED"]
            assert not unexpected, unexpected
            assert not page_errors, page_errors
            print(f"Chrome {browser.version}: workflow passed, {len(requests)} page requests to loopback.")
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--channel", default="chrome", help="Use chromium for bundled Playwright Chromium.")
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True, parents=True)
    run(args.screenshots, None if args.channel == "chromium" else args.channel)
