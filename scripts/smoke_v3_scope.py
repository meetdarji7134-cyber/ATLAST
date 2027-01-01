"""Check that a Chrome rewind does not retain data from the previous scope."""

import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from tests.test_app import running_server


REPORT = "Mandalay earthquake"


def timeline_count(page):
    titles = page.locator("#timeline [data-bucket]").evaluate_all("bars => bars.map(bar => bar.title)")
    return sum(int(title.split()[0]) for title in titles)


def rewind(page, cutoff):
    page.get_by_label("UTC cutoff", exact=True).fill(cutoff + "T12:00")
    page.get_by_role("button", name="Apply date and time").click()


def run():
    with TemporaryDirectory() as temporary, running_server(Path(temporary) / "scope.sqlite3") as server:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(**({"executable_path": os.environ["ATLAS_BROWSER"]} if os.getenv("ATLAS_BROWSER") else {"channel":"chrome"}), args=["--disable-background-networking"])
            context = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
            context.route("**/*", lambda route: route.continue_()
                          if route.request.url.startswith(server.origin + "/") else route.abort())
            page = context.new_page()
            errors, held = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))

            def intercept(route):
                if any(date in route.request.url for date in ("2020-01-01", "2019-01-01")):
                    held.append(route)
                else:
                    route.continue_()

            page.route("**/api/world?**", intercept)
            page.goto(server.origin + "/")
            card = page.locator("#inspector").get_by_text(REPORT, exact=True)
            marker = page.locator("#map-host .v3-map-location-picker option").filter(has_text=REPORT)
            expect(card).to_be_visible()
            expect(marker).to_have_count(1)
            assert timeline_count(page) == 22

            rewind(page, "2020-01-01")
            expect(card).to_have_count(0)
            expect(marker).to_have_count(0)
            assert not timeline_count(page)
            assert len(held) == 1
            held.pop().continue_()
            expect(page.locator("#inspector")).to_contain_text("Intelligence feed")
            expect(card).to_have_count(0)
            expect(marker).to_have_count(0)
            assert timeline_count(page) == 1

            page.goto(server.origin + "/workbench?view=locations&location=lisbon")
            briefing = page.locator("#view-content")
            aviation = briefing.get_by_role("heading", name="Commercial aviation", exact=True)
            expect(aviation).to_be_visible()
            count = page.locator("#inspector").get_by_text(re.compile(r"[1-9]\d* evidence records at this cutoff"))
            expect(count).to_be_visible()
            rewind(page, "2019-01-01")
            expect(aviation).to_have_count(0)
            expect(count).to_have_count(0)
            assert not timeline_count(page)
            assert len(held) == 1
            held.pop().fulfill(status=503, content_type="text/plain", body="Controlled replay outage")
            expect(briefing.get_by_text("Controlled replay outage")).to_be_visible()
            expect(briefing.get_by_role("button", name="Retry evidence request")).to_be_visible()
            expect(aviation).to_have_count(0)
            expect(count).to_have_count(0)
            assert not timeline_count(page)

            page.goto(server.origin + "/")
            expect(card).to_be_visible()
            domain = page.get_by_label("Domain", exact=True)
            domain.focus()
            domain.select_option("maritime")
            expect(page.locator("#workspace-tools .count-chip")).to_have_text("2 events")
            expect(domain).to_be_focused()
            assert timeline_count(page) == 2
            assert not errors, errors
            print("V3 Chrome scope checks passed: delayed rewind, failed location replay, density and keyboard focus.")
            context.close()
            browser.close()


if __name__ == "__main__":
    run()
