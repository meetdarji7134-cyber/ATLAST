"""Offline cinematic ATLAS walkthrough hosted by the same case server."""
from html import escape
import json
from urllib.parse import urlencode

STORY_ASSETS = {"story.css": "text/css", "story.js": "text/javascript"}
SCENES = ("The world", "The incident", "Exposure", "Financial consequences",
          "The decision", "Human review", "Engineering", "The outcome")


def render_story(context):
    payload = escape(json.dumps(context, ensure_ascii=False, separators=(",", ":")), quote=True)
    case_href = escape("/?" + urlencode({k: v for k, v in context.items() if k not in ("length", "motion")}), quote=True)
    nav = "".join(
        f'<button type="button" data-story-step="{step}"'
        f'{" aria-current=step" if step == 0 else ""}>{name}</button>'
        for step, name in enumerate(SCENES)
    )
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ATLAS · Guided case presentation</title>
  <link rel="stylesheet" href="/static/geo.css">
  <link rel="stylesheet" href="/static/story.css">
  <script defer src="/static/geo.js"></script>
  <script defer src="/static/story.js"></script>
</head>
<body class="story-page">
  <main class="story-app" data-story>
    <template data-story-context>{payload}</template>
    <header class="story-header">
      <a class="story-brand" href="{case_href}" aria-label="ATLAS Command Center">ATLAS</a>
      <span class="story-product">Guided case presentation</span>
      <a class="story-workspace" href="{case_href}">Open case workspace</a>
      <button type="button" data-story-fullscreen>Fullscreen</button>
    </header>

    <section class="story-stage" aria-label="Presentation">
      <article class="story-panel" aria-labelledby="story-heading">
        <div class="story-meta">
          <span data-story-index>Scene 1 of 8</span>
          <span data-story-time-scope>Exercise replay</span>
        </div>
        <h1 id="story-heading">The world</h1>
        <div class="story-content" data-story-content aria-busy="true">
          <p>Loading case data from the local workspace.</p>
        </div>
        <p class="story-sr" data-story-announcement role="status"></p>
        <noscript>
          <p>JavaScript is required for the guided camera and scene controls.</p>
          <a href="{case_href}">Use the complete local case workspace</a>.
        </noscript>
      </article>

      <section class="story-earth" aria-label="Geospatial view" data-geo-globe>
        <div class="story-earth-top">
          <div class="story-reference"><strong data-story-map-ref>Taiwan earthquake replay</strong><span>Local case data</span></div>
          <div class="geo-toolbar" data-map-controls hidden aria-label="Map controls">
            <button type="button" data-map-mode="3d" aria-pressed="true">3D</button>
            <button type="button" data-map-mode="2d" aria-pressed="false">2D</button>
            <button type="button" data-map-zoom="1" aria-label="Zoom map in">+</button>
            <button type="button" data-map-zoom="-1" aria-label="Zoom map out">−</button>
          </div>
        </div>
        <div class="story-map geo-stage" data-map-stage hidden>
          <canvas id="geo-webgl" aria-label="Interactive Earth. Use arrow keys to rotate and plus or minus to zoom." tabindex="0"></canvas>
          <canvas id="geo-overlay" aria-hidden="true"></canvas>
          <span class="story-map-credit">Natural Earth</span>
        </div>
        <div class="story-earth-bottom">
          <span id="geo-engine">Map initializing.</span><span id="geo-view-mode"></span>
        </div>
      </section>
    </section>

    <footer class="story-controls" aria-label="Presentation controls">
      <nav class="story-scenes" aria-label="Scenes">{nav}</nav>
      <div class="story-player">
        <div class="story-play-group">
          <button type="button" data-story-previous aria-label="Previous scene">←</button>
          <button type="button" data-story-play>Play</button>
          <button type="button" data-story-next aria-label="Next scene">→</button>
        </div>
        <div class="story-seek">
          <label class="story-sr" for="story-progress">Presentation time</label>
          <input id="story-progress" type="range" min="0" max="90" step="1" value="0">
          <output data-story-duration for="story-progress">0:00 / 1:30</output>
        </div>
        <label class="story-select">Pace
          <select data-story-pace>
            <option value="recruiter">90-second overview</option>
            <option value="engineering">5-minute engineering</option>
          </select>
        </label>
        <label class="story-motion"><input type="checkbox" data-story-motion> Reduced motion</label>
      </div>
      <p class="story-keyboard">Keyboard: ← and → scenes · Space play or pause · F fullscreen</p>
    </footer>
  </main>
</body>
</html>'''
