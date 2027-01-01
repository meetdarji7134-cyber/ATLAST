"""Optional silent screen capture of the actual V1 browser workflow."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import shutil

from playwright.sync_api import expect, sync_playwright

from tests.test_app import running_server


def record(destination):
    with TemporaryDirectory() as directory:
        temporary = Path(directory)
        with running_server(temporary / "recording.sqlite3") as server, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", args=["--disable-background-networking"])
            context = browser.new_context(
                viewport={"width": 1440, "height": 900}, record_video_dir=temporary,
                record_video_size={"width": 1280, "height": 800},
            )
            context.route("**/*", lambda route: route.continue_()
                          if route.request.url.startswith(server.origin + "/") else route.abort())
            page = context.new_page()
            video = page.video
            page.goto(server.origin + "/story")
            expect(page.locator("[data-story-content][aria-busy=false]")).to_be_visible()
            page.wait_for_timeout(2500)
            page.get_by_role("button", name="The incident", exact=True).click()
            expect(page.locator("[data-story-content][aria-busy=false]")).to_be_visible()
            page.wait_for_timeout(4500)
            page.get_by_role("button", name="The decision", exact=True).click()
            expect(page.get_by_text("$63,000", exact=True)).to_be_visible()
            page.wait_for_timeout(2500)
            page.get_by_role("button", name="6 days", exact=True).click()
            expect(page.get_by_text("0 lots", exact=True)).to_be_visible()
            page.wait_for_timeout(3000)
            page.goto(server.origin + "/global?hours=24")
            expect(page.get_by_role("heading", name="Global Intelligence")).to_be_visible()
            page.wait_for_timeout(3500)
            page.get_by_role("link", name="Compare 6 days").click()
            page.wait_for_timeout(4500)
            page.goto(server.origin + "/?hours=24")
            expect(page.get_by_text("$63,000.00", exact=True)).to_be_visible()
            page.wait_for_timeout(3500)
            page.get_by_role("navigation", name="Exercise checkpoints").get_by_role("link", name="T+48h").click()
            expect(page.locator(".source-panel").get_by_text("Approval blocked")).to_be_visible()
            page.wait_for_timeout(4000)
            page.goto(server.origin + "/lab?hours=24")
            expect(page.get_by_role("heading", name="Intervention comparison")).to_be_visible()
            page.wait_for_timeout(3500)
            page.goto(server.origin + "/investigate?hours=24&q=What+changes+if+downtime+is+six+days%3F")
            expect(page.get_by_role("heading", name="Investigations")).to_be_visible()
            page.wait_for_timeout(4000)
            page.goto(server.origin + "/evaluation?cutoff=naka-june")
            expect(page.get_by_role("heading", name="Public disclosure replay")).to_be_visible()
            page.wait_for_timeout(3500)
            context.close()
            destination.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(video.path(), destination)
            browser.close()
            print(f"Recorded {destination} ({destination.stat().st_size:,} bytes).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    record(parser.parse_args().destination)
