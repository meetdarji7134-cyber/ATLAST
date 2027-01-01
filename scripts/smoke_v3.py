"""Exercise the V3 workbench in real Chrome with a disposable local database."""

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from playwright.sync_api import expect, sync_playwright

from tests.test_app import running_server


VIEWPORTS = [(1440, 900), (1512, 982), (1920, 1080), (1366, 768), (820, 1180), (390, 844)]


def run(screenshots=None, measurements=None):
    with TemporaryDirectory() as temporary, running_server(Path(temporary) / "workbench.sqlite3") as server:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(**({"executable_path": os.environ["ATLAS_BROWSER"]} if os.getenv("ATLAS_BROWSER") else {"channel":"chrome"}), args=["--disable-background-networking"])
            context = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
            requests, errors, failed, data = [], [], [], {"viewports": []}
            origin = server.origin
            context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())
            context.on("request", lambda request: requests.append(request.url))
            context.on("response", lambda response: failed.append(response.url) if response.status >= 400 else None)
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))

            def capture(name):
                if screenshots:
                    page.screenshot(path=screenshots / f"{name}.png", animations="disabled")

            def route(name):
                page.get_by_role("navigation", name="Workspaces").get_by_role("button", name=name, exact=True).click()

            def marks(tab):
                return tab.evaluate("""() => Object.fromEntries(
                    performance.getEntriesByType('mark').filter(item => item.name.startsWith('atlas-'))
                    .map(item => [item.name, Math.round(item.startTime*100)/100]))""")

            def ready(tab):
                expect(tab.locator("#map-host")).to_have_attribute("data-mode", "3d", timeout=10000)
                expect(tab.locator("#inspector").get_by_role("button", name="Portugal", exact=True)).to_be_visible()

            def find(query):
                page.keyboard.press("Control+k")
                dialog = page.get_by_role("dialog")
                expect(dialog).to_be_visible()
                dialog.get_by_role("searchbox").fill(query)
                dialog.get_by_role("searchbox").press("ArrowDown")
                page.keyboard.press("Enter")
                expect(dialog).not_to_be_visible()

            def set_cutoff(value):
                page.get_by_label("UTC cutoff", exact=True).fill(value)
                page.get_by_role("button", name="Apply date and time").click()
                expect(page.locator("#top-date")).to_have_text(value[:10])

            page.goto(origin + "/")
            ready(page)
            data["initial_marks_ms"] = marks(page)
            expect(page.locator("#map-host")).to_have_attribute("data-mode", "3d")
            expect(page.get_by_role("heading", name="Global overview")).to_be_visible()
            capture("01-global-dark")

            page.get_by_role("button", name="Map", exact=True).click()
            expect(page.locator("#map-host")).to_have_attribute("data-mode", "2d")
            page.get_by_role("button", name="Globe", exact=True).click()
            expect(page.locator("#map-host")).to_have_attribute("data-mode", "3d")
            page.get_by_label("Region", exact=True).select_option("europe")
            page.get_by_label("Region", exact=True).select_option("")
            start = perf_counter()
            find("Portugal")
            expect(page.get_by_role("heading", name="Portugal", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="Lisbon", exact=True)).to_be_visible()
            data["select_country_ms"] = round((perf_counter() - start) * 1000, 2)
            capture("02-country")
            page.get_by_role("button", name="Lisbon", exact=True).click()
            expect(page.get_by_role("heading", name="Lisbon", exact=True)).to_be_visible()
            capture("03-city")
            page.get_by_role("button", name="Open briefing", exact=True).click()
            expect(page.get_by_role("heading", name="Commercial aviation", exact=True)).to_be_visible()
            capture("04-location")
            page.locator("[data-pin-city]").click()
            expect(page.locator("[data-pin-city]")).to_have_text("Unpin city")
            page.locator("#compare-city").select_option("rotterdam")
            expect(page.locator(".atlas-pair summary").first).to_be_visible()
            page.locator(".atlas-pair summary").first.click()
            expect(page.locator(".pair-grid").first).to_be_visible()
            capture("04b-comparison")
            page.locator("#compare-city").select_option("")
            page.locator("[data-pin-city]").click()
            page.get_by_role("button", name="Flights", exact=True).click()
            expect(page.get_by_role("heading", name="Commercial aviation", exact=True)).to_be_visible()
            capture("05-flights")

            find("Rotterdam")
            expect(page.get_by_role("heading", name="Rotterdam", exact=True)).to_be_visible()
            page.get_by_role("button", name="Open briefing", exact=True).click()
            page.get_by_role("button", name="Shipping", exact=True).click()
            expect(page.get_by_role("heading", name="Commercial maritime", exact=True)).to_be_visible()
            capture("06-shipping")
            route("Investigations")
            page.get_by_label("Question", exact=True).fill("What has been reported about commercial maritime activity near Rotterdam?")
            page.get_by_role("button", name="Investigate", exact=True).click()
            expect(page.get_by_role("heading", name="Cited records")).to_be_visible()
            capture("07-investigations")

            route("Intelligence feed")
            expect(page.get_by_role("table")).to_be_visible()
            capture("08-feed")
            find("Mandalay earthquake")
            route("Relationship graph")
            expect(page.get_by_text("OCHA appeal refers to the documented earthquake", exact=False)).to_be_visible()
            capture("09-relationships")

            find("Synthetic storm shelter intake")
            route("Investigations")
            page.get_by_label("Question", exact=True).fill(
                "If 90 people need shelter, 35 beds already exist and the incremental budget is zero, report the unresolved requirement."
            )
            page.get_by_role("button", name="Investigate", exact=True).click()
            expect(page.get_by_role("heading", name="Structured interpretation")).to_be_visible()
            expect(page.locator("#interpretation-form [name=x_budget]")).to_have_value("0")
            expect(page.locator("#interpretation-form [name=x_people]")).to_have_value("90")
            expect(page.get_by_text("55 modeled shelter places remain unmet.", exact=False)).to_be_visible()
            capture("10-analyst-interpretation")
            page.get_by_role("button", name="Open edited comparison").click()
            expect(page.get_by_role("button", name="Run comparison")).to_be_visible()
            expect(page.locator("#scenario-form [name=x_budget]")).to_have_value("0")
            capture("11-scenario")
            page.get_by_label("Decision rationale").fill("Simulated readiness review of explicitly interpreted inputs.")
            page.get_by_role("button", name="Submit scenario").click()
            expect(page.get_by_role("heading", name="Decision center", exact=True)).to_be_visible()
            page.get_by_label("Demo persona").select_option("reviewer")
            set_cutoff("2025-04-20T13:00")
            page.get_by_label("Disposition").select_option("comparison")
            page.get_by_label("Review note").fill("Reviewed the exercise scope and zero budget.")
            with page.expect_response(lambda result: result.url == origin+"/world/review") as review:
                page.get_by_role("button", name="Record review").click()
            assert review.value.status == 303, (review.value.status, review.value.text())
            expect(page.get_by_text("Comparison", exact=True)).to_be_visible()
            page.get_by_label("Demo persona").select_option("analyst")
            find("Synthetic port backlog")
            route("Scenario lab")
            page.get_by_role("button", name="Port congestion", exact=False).first.click()
            page.get_by_label("Decision rationale").fill("Prepared a feasible modeled port comparison.")
            page.get_by_role("button", name="Submit scenario").click()
            expect(page.get_by_role("heading", name="Decision center", exact=True)).to_be_visible()
            page.get_by_label("Demo persona").select_option("reviewer")
            set_cutoff("2025-04-20T14:00")
            page.get_by_label("Review note").fill("Authorize the feasible port exercise option.")
            with page.expect_response(lambda result: result.url == origin+"/world/review") as review:
                page.get_by_role("button", name="Record review").click()
            assert review.value.status == 303, (review.value.status, review.value.text())
            expect(page.get_by_text("Active simulated decision", exact=True)).to_be_visible()
            capture("12-decisions")
            set_cutoff("2025-04-19T12:00")
            expect(page.get_by_text("There are no proposals at this cutoff.", exact=False)).to_be_visible()

            route("Data sources")
            page.get_by_role("button", name="Open-Meteo · Lisbon", exact=False).click()
            expect(page.get_by_role("heading", name="Open-Meteo", exact=True)).to_be_visible()
            capture("13-source-health")
            route("Settings")
            page.get_by_role("button", name="Silver light").click()
            route("Global overview")
            expect(page.locator("html")).to_have_attribute("data-theme","light")
            page.get_by_role("button", name="Return to all events", exact=True).click()
            capture("14-global-light")
            route("Settings")
            page.get_by_role("button", name="Graphite dark").click()

            for width, height in VIEWPORTS:
                viewport = {"width": width, "height": height}
                tab = context.new_page()
                tab.set_viewport_size(viewport)
                tab.on("pageerror", lambda error: errors.append(str(error)))
                tab.goto(origin + "/")
                ready(tab)
                stage = tab.locator("#map-host").bounding_box()
                assert stage and stage["width"] > width * (.58 if width >= 1366 else .41), (viewport,stage)
                assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth"), viewport
                expect(tab.get_by_role("region", name="Historical replay")).to_be_visible()
                data["viewports"].append(viewport | {"map_width":round(stage["width"],2),"map_height":round(stage["height"],2)})
                if width == 390 and screenshots:
                    tab.screenshot(path=screenshots/"15-mobile.png", animations="disabled")
                tab.close()
            metrics_session = context.new_cdp_session(page)
            metrics_session.send("Performance.enable")
            data["browser_js_heap_mib"] = next(round(row["value"] / 1024**2, 2) for row in
                metrics_session.send("Performance.getMetrics")["metrics"] if row["name"] == "JSHeapUsedSize")
            data["browser"] = browser.version
            data["browser_requests"] = len(requests)
            assert all(url.startswith(origin + "/") for url in requests), requests
            assert not errors, errors
            assert not failed, failed
            if measurements:
                measurements.write_text(json.dumps(data,indent=2) + "\n")
            print(json.dumps(data, indent=2))
            context.close()
            browser.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--screenshots", type=Path)
    cli.add_argument("--measurements", type=Path)
    args = cli.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True,exist_ok=True)
    run(args.screenshots,args.measurements)
