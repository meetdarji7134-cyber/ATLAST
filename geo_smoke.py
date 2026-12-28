"""Run the real-Chrome Global Intelligence workflow and an independent 2D fallback."""
from argparse import ArgumentParser
from contextlib import contextmanager
from pathlib import Path
from statistics import median
import tempfile
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from app import CaseServer


@contextmanager
def local_server():
    with tempfile.TemporaryDirectory() as directory:
        with CaseServer(0, Path(directory) / "geo-smoke.sqlite3", quiet=True) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                yield server.origin
            finally:
                server.shutdown()
                worker.join()


def run(screenshots=None):
    with local_server() as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1440, "height": 1080})
        page.set_default_timeout(8000)
        destinations = []
        errors = []
        page.on("request", lambda event: destinations.append(event.url))
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())
        page.goto(origin + "/global?hours=24", wait_until="networkidle")
        globe = page.locator("[data-geo-globe]")
        expect(globe).to_have_attribute("data-geo-mode", "3d")
        expect(page.get_by_role("heading", name="Hualien mainshock")).to_be_visible()
        expect(page.get_by_text("M 7.4", exact=True)).to_be_visible()
        expect(page.get_by_role("cell", name="28.6 km", exact=True)).to_be_visible()
        expect(page.get_by_role("cell", name="114.9 km", exact=True)).to_be_visible()
        expect(page.get_by_text("$97,000", exact=True)).to_be_visible()
        if screenshots:
            page.screenshot(path=screenshots / "global-intelligence.png", animations="disabled")

        rendering = page.evaluate("""async () => {
            const globe = document.querySelector('[data-geo-globe]').atlasGeo;
            const gl = document.querySelector('#geo-webgl').getContext('webgl');
            const extension = gl.getExtension('WEBGL_debug_renderer_info');
            const renderer = extension ? gl.getParameter(extension.UNMASKED_RENDERER_WEBGL)
                : gl.getParameter(gl.RENDERER);
            const intervals = await new Promise(resolve => {
                let last = null;
                const interval = [];
                function frame(time) {
                    if (last !== null) interval.push(time - last);
                    last = time;
                    globe.setView({longitude: 106 + interval.length * 0.3}, false);
                    if (interval.length < 60) requestAnimationFrame(frame);
                    else resolve(interval);
                }
                requestAnimationFrame(frame);
            });
            return {renderer, intervals};
        }""")
        samples = sorted(rendering["intervals"])
        print(f"3D renderer: {rendering['renderer']}; 60 scripted rotation frame intervals: "
              f"p50 {median(samples):.1f} ms, p95 {samples[56]:.1f} ms")

        page.get_by_label("Find an incident or location").fill("Hualien")
        page.get_by_role("button", name="Locate", exact=True).first.click()
        expect(page.get_by_text("Centered on Hualien mainshock.")).to_be_visible()
        page.get_by_role("button", name="2D", exact=True).click()
        expect(globe).to_have_attribute("data-geo-mode", "2d")
        page.get_by_role("button", name="3D", exact=True).click()
        expect(globe).to_have_attribute("data-geo-mode", "3d")
        page.get_by_label("Screening radius").select_option("200")
        page.get_by_role("button", name="Apply", exact=True).click()
        expect(page.get_by_role("row", name="Fab B", exact=False)).to_contain_text("Inside screen")
        page.get_by_role("link", name="Fab B", exact=True).click()
        expect(page.get_by_text("No baseline procurement model for this site.")).to_be_visible()
        expect(page.get_by_text("Chip Y", exact=True).first).to_be_visible()
        page.get_by_role("link", name="Fab A", exact=True).click()
        page.get_by_role("link", name="Compare 6 days").click()
        expect(page.get_by_text("6 assumed days · 0 lots · simulated USD")).to_be_visible()
        page.get_by_role("link", name="T+384h Disclosure").click()
        page.get_by_text("Public facility and financial references", exact=True).click()
        expect(page.get_by_text("2,161,735,800,000 TWD", exact=True)).to_be_visible()
        page.get_by_role("link", name="T+0h Alert").click()
        expect(page.get_by_text("The replay has no verified origin at this checkpoint.")).to_be_visible()
        expect(page.get_by_text("2,161,735,800,000 TWD", exact=True)).to_have_count(0)
        page.get_by_role("link", name="T+24h USGS report").click()
        page.set_viewport_size({"width": 390, "height": 844})
        expect(globe).to_have_attribute("data-geo-mode", "3d")
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth"), "Mobile horizontal overflow"
        if screenshots:
            page.screenshot(path=screenshots / "global-mobile.png", animations="disabled")
        assert not errors, errors
        assert destinations and all(item.startswith(origin + "/") for item in destinations), destinations
        browser.close()

        browser = playwright.chromium.launch(channel="chrome", args=["--disable-webgl"])
        fallback = browser.new_page(viewport={"width": 1024, "height": 768})
        fallback.goto(origin + "/global?hours=24", wait_until="networkidle")
        expect(fallback.locator("[data-geo-globe]")).to_have_attribute("data-geo-mode", "2d")
        expect(fallback.get_by_role("button", name="3D", exact=True)).to_be_disabled()
        expect(fallback.get_by_role("cell", name="28.6 km", exact=True)).to_be_visible()
        browser.close()
        print(f"Geospatial browser workflow passed. {len(destinations)} requests, all loopback. "
              "Forced WebGL-off fallback passed.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    arguments = parser.parse_args()
    if arguments.screenshots:
        arguments.screenshots.mkdir(parents=True, exist_ok=True)
    run(arguments.screenshots)
