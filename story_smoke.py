"""Exercise the read-only cinematic app and capture optional local presentation frames."""
from argparse import ArgumentParser
from contextlib import contextmanager
from pathlib import Path
import tempfile
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from app import CaseServer

CASE = "taiwan-2024"
SITE = "fab-a"


@contextmanager
def story_server():
    with tempfile.TemporaryDirectory() as directory:
        with CaseServer(0, Path(directory) / "story-smoke.sqlite3", quiet=True) as server:
            inputs = {"days": 14, "stock": 600, "capacity": 800}
            proposal = server.store.propose(CASE, 384, SITE, inputs, "analyst", "story-smoke-proposal",
                                            "Browser test proposal")
            server.store.review(CASE, 384, proposal["id"], "reviewer", "story-smoke-review", "accepted",
                                "Browser test operational authorization")
            server.store.record_outcome(CASE, 384, SITE, proposal["id"], "reviewer", "story-smoke-outcome", 6,
                                        "Browser test exercise outcome")
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield server.origin
            finally:
                server.shutdown()
                thread.join()


def run(screenshots=None):
    with story_server() as origin, sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1512, "height": 982}, device_scale_factor=1.5)
        page.set_default_timeout(8000)
        requests, page_errors, held = [], [], []
        hold = {"case24": False}

        def gate(route):
            url = route.request.url
            if not url.startswith(origin + "/"):
                route.abort()
            elif (hold["case24"] and urlsplit(url).path == "/api/case" and
                  parse_qs(urlsplit(url).query).get("hours") == ["24"]):
                held.append(route)
            else:
                route.continue_()

        page.route("**/*", gate)
        page.on("request", lambda request: requests.append((request.method, request.url)))
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.goto(origin + "/story?hours=384", wait_until="networkidle")
        page.locator("[data-story-content]").wait_for()
        expect(page.get_by_role("heading", name="The world", exact=True)).to_be_visible()
        expect(page.locator("[data-geo-globe]")).to_have_attribute("data-geo-mode", "3d")
        expect(page.locator("[data-story-time-scope]")).to_have_text("T+0h · exercise replay")
        expect(page.get_by_label("Presentation time")).to_have_attribute("max", "90")
        if screenshots:
            expect(page.locator("[data-geo-globe]")).to_have_attribute("data-camera", "settled")
            page.screenshot(path=screenshots / "story-world.png", animations="disabled")

        hold["case24"] = True
        page.get_by_role("button", name="The incident", exact=True).click()
        page.get_by_role("button", name="The outcome", exact=True).click()
        expect(page.get_by_text("Authorized simulated decision")).to_be_visible()
        expect(page.get_by_text("$82,000", exact=True)).to_be_visible()
        expect(page.locator("[data-story-time-scope]")).to_have_text("T+384h · exercise replay")
        hold["case24"] = False
        for route in held:
            try:
                route.continue_()
            except Exception:
                # Chromium can discard the promise and route on cancellation.
                pass
        expect(page.locator("[data-story-content]")).to_contain_text("This recorded exercise outcome used 6 disruption days.")

        page.get_by_role("button", name="The incident", exact=True).click()
        expect(page.get_by_text("M 7.4", exact=True)).to_be_visible()
        if screenshots:
            expect(page.locator("[data-geo-globe]")).to_have_attribute("data-camera", "settled")
            page.screenshot(path=screenshots / "story-incident.png", animations="disabled")
        page.get_by_role("button", name="Exposure", exact=True).click()
        expect(page.get_by_text("Fab A manufactures Chip X", exact=True)).to_be_visible()
        page.get_by_role("button", name="Financial consequences", exact=True).click()
        expect(page.get_by_role("meter", name="14 days · 50% weight: 800 lots")).to_be_visible()
        page.get_by_role("button", name="The decision", exact=True).click()
        expect(page.get_by_text("$63,000", exact=True)).to_be_visible()
        if screenshots:
            expect(page.locator("[data-geo-globe]")).to_have_attribute("data-camera", "settled")
            page.screenshot(path=screenshots / "story-decision.png", animations="disabled")
        page.get_by_role("button", name="6 days", exact=True).click()
        expect(page.get_by_text("0 lots", exact=True)).to_be_visible()
        expect(page.get_by_text("$15,000", exact=True).first).to_be_visible()

        page.get_by_role("button", name="Human review", exact=True).click()
        expect(page.get_by_text("Approval blocked", exact=True)).to_be_visible()
        page.get_by_role("button", name="T+384h · restored").click()
        expect(page.get_by_text("Eligible for review", exact=True)).to_be_visible()
        page.get_by_role("button", name="Engineering", exact=True).click()
        page.get_by_role("button", name="Ontology", exact=True).click()
        expect(page.get_by_text("2 selected-site links", exact=False)).to_be_visible()

        page.get_by_label("Pace").select_option("engineering")
        expect(page.get_by_label("Presentation time")).to_have_attribute("max", "300")
        page.get_by_label("Reduced motion").check()
        expect(page.locator("[data-story]")).to_have_attribute("data-reduced-motion", "true")
        page.get_by_role("button", name="Fullscreen", exact=True).click()
        expect(page.get_by_role("button", name="Exit fullscreen")).to_be_visible()
        assert page.evaluate("Boolean(document.fullscreenElement || document.querySelector('[data-story]').dataset.stageExpanded === 'true')")
        page.get_by_role("button", name="Exit fullscreen").click()
        page.evaluate("document.activeElement.blur()")
        page.keyboard.press("ArrowRight")
        expect(page.get_by_role("heading", name="The outcome", exact=True)).to_be_visible()
        page.keyboard.press("ArrowLeft")
        expect(page.get_by_role("heading", name="Engineering", exact=True)).to_be_visible()
        page.get_by_role("button", name="Play", exact=True).click()
        expect(page.get_by_role("button", name="Pause", exact=True)).to_be_visible()
        page.get_by_role("button", name="Pause", exact=True).click()
        page.get_by_label("Pace").select_option("recruiter")

        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_role("button", name="The decision", exact=True).click()
        expect(page.get_by_text("0 lots", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth"), "Mobile horizontal overflow"
        if screenshots:
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=screenshots / "story-mobile.png", animations="disabled")

        page.goto(origin + "/story?motion=reduced", wait_until="networkidle")
        page.get_by_label("Presentation time").evaluate("""input => {
            input.value = '51';
            input.dispatchEvent(new Event('change', {bubbles: true}));
        }""")
        expect(page.get_by_text("$63,000", exact=True)).to_be_visible()
        page.get_by_role("button", name="Play", exact=True).click()
        expect(page.get_by_text("0 lots", exact=True)).to_be_visible()
        page.get_by_role("button", name="Pause", exact=True).click()
        assert requests and all(method == "GET" and url.startswith(origin + "/") for method, url in requests), requests
        assert not page_errors, page_errors
        browser.close()

        browser = p.chromium.launch(channel="chrome", args=["--disable-webgl"])
        fallback = browser.new_page(viewport={"width": 1024, "height": 768}, reduced_motion="reduce")
        fallback.goto(origin + "/story?length=engineering&motion=reduced", wait_until="networkidle")
        expect(fallback.locator("[data-geo-globe]")).to_have_attribute("data-geo-mode", "2d")
        expect(fallback.get_by_role("button", name="3D", exact=True)).to_be_disabled()
        expect(fallback.get_by_label("Reduced motion")).to_be_checked()
        expect(fallback.get_by_label("Presentation time")).to_have_attribute("max", "300")
        fallback.get_by_role("button", name="The decision", exact=True).click()
        expect(fallback.get_by_text("$63,000", exact=True)).to_be_visible()
        browser.close()
        print(f"Cinematic case workflow passed with WebGL and forced 2D. {len(requests)} loopback GETs, no writes.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    options = parser.parse_args()
    if options.screenshots:
        options.screenshots.mkdir(parents=True, exist_ok=True)
    run(options.screenshots)
