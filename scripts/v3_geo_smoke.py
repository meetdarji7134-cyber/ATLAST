"""Exercise the V3 offline map in Chrome using the application's real static responses."""

import argparse
import json
from pathlib import Path
from statistics import median

from playwright.sync_api import expect, sync_playwright

from scripts.geo_smoke import local_server

HTML = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>ATLAS map review</title>
<link rel="stylesheet" href="/static/v3-map.css"><link rel="stylesheet" href="/map-review.css">
<main id="map"></main><script type="module" src="/map-review.js"></script></html>"""
CSS = "html,body {margin:0;background:#101214;} #map{position:absolute;inset:0;}"
JS = """import { createAtlasMap } from '/static/v3-map.js';
const payload = await fetch('/api/world').then(response => response.json());
window.map = await createAtlasMap(document.querySelector('#map'), {
  data: {events:payload.events},
  onSelect: item => { document.body.dataset.selected = item.id; }
});
performance.mark('map-mounted');
requestAnimationFrame(() => requestAnimationFrame(() => {
  performance.mark('map-painted');
  document.body.dataset.mapReady = 'true';
}));"""
POLICY = "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' data:"


def harness(page, origin, *, missing=False):
    requested, errors = [], []
    page.on("request", lambda request: requested.append(request.url))
    page.on("pageerror", lambda error: errors.append(str(error)))

    def local(route):
        url = route.request.url
        if not url.startswith(origin + "/"):
            route.abort()
        elif url == origin + "/map-review":
            route.fulfill(content_type="text/html", body=HTML, headers={"Content-Security-Policy": POLICY})
        elif url == origin + "/map-review.js":
            route.fulfill(content_type="text/javascript", body=JS)
        elif url == origin + "/map-review.css":
            route.fulfill(content_type="text/css", body=CSS)
        elif missing and url.endswith("/static/v3-earth.json"):
            route.fulfill(status=503)
        else:
            route.continue_()

    page.route("**/*", local)
    page.goto(origin + "/map-review")
    expect(page.locator("body")).to_have_attribute("data-map-ready", "true")
    return requested, errors


def save(page, folder, name):
    if folder:
        page.screenshot(path=folder / (name + ".png"), animations="disabled")


def run(screenshots):
    with local_server() as origin, sync_playwright() as toolkit:
        browser = toolkit.chromium.launch(channel="chrome")
        context = browser.new_context(viewport={"width": 1512, "height": 982}, reduced_motion="reduce")
        page = context.new_page()
        requests, errors = harness(page, origin)
        host = page.locator("#map")
        expect(host).to_have_attribute("data-mode", "3d")
        expect(page.get_by_role("button", name="Globe", exact=True)).to_have_attribute("aria-pressed", "true")
        save(page, screenshots, "world-dark")

        page.get_by_role("button", name="Map locations", exact=True).click()
        page.get_by_role("listbox", name="Map locations").select_option("portugal")
        page.get_by_role("button", name="Open selected location").click()
        expect(page.locator("body")).to_have_attribute("data-selected", "portugal")
        assert page.evaluate("() => map.getState().zoom") == 13
        save(page, screenshots, "country-dark")

        page.get_by_role("button", name="Map", exact=True).click()
        expect(host).to_have_attribute("data-mode", "2d")
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        visible_xy = page.evaluate("() => map.project(-9.1393, 38.7223)")
        page.mouse.click(*visible_xy)
        expect(page.locator("body")).to_have_attribute("data-selected", "lisbon")
        assert page.evaluate("() => map.getState().zoom") > 100
        save(page, screenshots, "city-dark")

        page.get_by_role("button", name="Map layers", exact=True).click()
        page.get_by_role("checkbox", name="Borders").uncheck()
        assert page.evaluate("() => map.getState().layers.boundaries") is False
        page.keyboard.press("Escape")
        expect(page.get_by_role("button", name="Map layers", exact=True)).to_be_focused()

        map_surface = page.get_by_role("region", name="Interactive world map", exact=False)
        map_surface.focus()
        page.keyboard.press("Home")
        page.keyboard.press("ArrowRight")
        assert page.evaluate("() => map.getState().longitude") > 9
        page.keyboard.press("=")
        assert page.evaluate("() => map.getState().zoom") > 1
        page.get_by_role("button", name="Reset map view").click()
        page.evaluate("() => {map.setLayer('boundaries', true); map.setTheme('light'); map.setMode('3d');}")
        expect(host).to_have_attribute("data-theme", "light")
        save(page, screenshots, "world-light")

        measurement = page.evaluate("""async () => {
          const gl = document.querySelector('.v3-map-globe').getContext('webgl');
          const info = gl.getExtension('WEBGL_debug_renderer_info');
          const renderer = gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER);
          const intervals = await new Promise(resolve => {
            let last = null;
            const values = [];
            function step(time) {
              if (last !== null) values.push(time - last);
              last = time;
              map.focus({longitude:9 + values.length * .38, latitude:24}, {zoom:1, select:false});
              if (values.length < 60) requestAnimationFrame(step);
              else resolve(values);
            }
            requestAnimationFrame(step);
          });
          const navigation = performance.getEntriesByType('navigation')[0];
          return {renderer, intervals, mapMounted:performance.getEntriesByName('map-mounted')[0].startTime,
                  mapPainted:performance.getEntriesByName('map-painted')[0].startTime,
                  domReady:navigation.domContentLoadedEventEnd};
        }""")
        intervals = sorted(measurement.pop("intervals"))
        measurement.update(frame_median_ms=round(median(intervals), 2), frame_p95_ms=round(intervals[56], 2))
        assert not errors and all(url.startswith(origin + "/") for url in requests), (errors, requests)
        context.close()

        phone = browser.new_context(viewport={"width": 393, "height": 852}, is_mobile=True, has_touch=True,
                                    device_scale_factor=3, reduced_motion="reduce")
        phone.add_init_script("""const context = HTMLCanvasElement.prototype.getContext;
          HTMLCanvasElement.prototype.getContext = function (kind, ...args) {
            return kind === 'webgl' ? null : context.call(this, kind, ...args);
          };""")
        page = phone.new_page()
        phone_requests, phone_errors = harness(page, origin, missing=True)
        expect(page.locator("#map")).to_have_attribute("data-mode", "2d")
        expect(page.get_by_text("Boundaries unavailable")).to_be_attached()
        expect(page.get_by_role("button", name="Globe", exact=True)).to_be_disabled()
        page.get_by_role("button", name="Map locations", exact=True).click()
        page.get_by_role("listbox", name="Map locations").select_option("rotterdam")
        page.get_by_role("button", name="Open selected location").click()
        expect(page.locator("body")).to_have_attribute("data-selected", "rotterdam")
        assert not phone_errors and all(url.startswith(origin + "/") for url in phone_requests)
        assert page.evaluate("() => document.body.scrollWidth <= window.innerWidth")
        phone.close()
        browser.close()
        measurement.update(loopback_requests=len(requests) + len(phone_requests), forced_fallback=True)
        return measurement


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    result = json.dumps(run(args.screenshots), indent=2)
    if args.report:
        args.report.write_text(result + "\n")
    print(result)
