"""Chrome V1 workflow and viewport checks using a disposable case database."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from inventory import UPLOAD_SAMPLE
from tests.test_app import running_server


def run(target):
    with TemporaryDirectory() as directory, running_server(Path(directory) / "case.sqlite3") as server:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", args=["--disable-background-networking"])
            context = browser.new_context(viewport={"width": 1440, "height": 1000},
                                          reduced_motion="reduce", device_scale_factor=2)
            metrics = {"requests": [], "errors": []}

            def scope(route):
                if route.request.url.startswith(server.origin + "/"):
                    route.continue_()
                else:
                    route.abort()

            context.on("request", lambda request: metrics["requests"].append(request.url))
            context.route("**/*", scope)
            page = context.new_page()
            page.on("pageerror", lambda error: metrics["errors"].append(str(error)))

            def goto(path):
                response = page.goto(server.origin + path)
                assert response and response.ok, path

            goto("/?hours=24")
            page.keyboard.press("Tab")
            expect(page.get_by_role("link", name="Skip to case")).to_be_focused()
            expect(page.get_by_text("$63,000.00", exact=True)).to_be_visible()

            for name, width, height in (("command-desktop", 1440, 1000), ("command-laptop", 1280, 800),
                                        ("command-tablet", 820, 1180), ("command-mobile", 390, 844)):
                preview = context.new_page()
                preview.set_viewport_size({"width": width, "height": height})
                preview.goto(server.origin + "/?hours=24")
                assert preview.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
                expect(preview.get_by_role("heading", name="Taiwan earthquake replay")).to_be_visible()
                if target:
                    preview.screenshot(path=target / f"{name}.png", animations="disabled")
                preview.close()

            goto("/data?hours=24")
            page.locator('input[name="inventory_file"]').set_input_files(UPLOAD_SAMPLE)
            page.get_by_role("button", name="Preview upload").click()
            expect(page.get_by_role("heading", name="Quarantined (1)")).to_be_visible()
            page.get_by_role("button", name="Confirm 3 accepted rows").click()
            page.get_by_role("link", name="Apply confirmed positions").click()
            case = page.request.get(server.origin + "/api/case?hours=24&mode=inventory").json()
            assert case["scenario_inputs"] == {"days": 14, "stock": 450, "capacity": 590}
            page.get_by_label("Proposal reason").fill("Use reconciled stock and qualified backup.")
            page.get_by_role("button", name="Save proposal").click()
            expect(page.get_by_role("status")).to_contain_text("proposal recorded")
            goto("/decisions?hours=48&role=reviewer")
            expect(page.get_by_role("button", name="Accept proposal")).to_be_disabled()
            goto("/decisions?hours=24&role=reviewer")
            page.get_by_label("Review reason").fill("Review the captured inventory and scenario.")
            page.get_by_role("button", name="Accept proposal").click()
            expect(page.get_by_text("Active simulated operational decision")).to_be_visible()

            goto("/?hours=24&days=6")
            expect(page.get_by_text("Hold the order", exact=True)).to_be_visible()
            page.get_by_label("Proposal reason").fill("Keep the six-day scenario available for comparison.")
            page.get_by_role("button", name="Save proposal").click()
            goto("/decisions?hours=24&role=reviewer")
            expect(page.get_by_role("button", name="Accept proposal")).to_be_disabled()
            page.get_by_label("Review reason").fill("Approve this comparison without replacing the operational plan.")
            page.get_by_role("button", name="Approve scenario only").click()
            expect(page.get_by_text("Scenario approval only", exact=True)).to_be_visible()
            goto("/decisions?hours=384&role=reviewer")
            page.get_by_label("Exercise follow-up duration (days)").fill("8")
            page.get_by_label("Outcome reason").fill("Simulated eight-day recovery checkpoint.")
            page.get_by_role("button", name="Record simulated outcome").click()
            expect(page.get_by_text("Simulated eight-day recovery checkpoint.")).to_be_visible()

            goto("/ontology?hours=24&entity=fab-a")
            expect(page.get_by_text("1 distinct customer order in this trace.")).to_be_visible()
            goto("/lab?hours=24")
            expect(page.get_by_role("heading", name="Intervention comparison")).to_be_visible()
            if target:
                page.screenshot(path=target / "simulation-lab.png", animations="disabled")
            goto("/investigate?hours=24&q=What+changes+if+downtime+is+six+days%3F")
            expect(page.get_by_role("heading", name="Investigations")).to_be_visible()
            expect(page.locator(".evidence-panel, #investigation-result").first).not_to_have_count(0)
            goto("/evaluation?cutoff=naka-may")
            expect(page.get_by_role("heading", name="Public disclosure replay")).to_be_visible()
            rewind = page.request.get(server.origin + "/api/case?hours=0&mode=inventory")
            state = json.loads(rewind.text())
            assert not state["decisions"] and not state["outcomes"] and not state["inventory"]
            assert state["plan"]["order"] == 800
            assert all(url.startswith(server.origin + "/") for url in metrics["requests"])
            assert not metrics["errors"], metrics["errors"]
            print(f"V1 Chrome {browser.version}: {len(metrics['requests'])} browser requests, all loopback.")
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True, parents=True)
    run(args.screenshots)
