/* ATLAS case presenter. Scene state is read from the same scoped APIs as the workspaces. */
(() => {
  "use strict";

  const SCENES = Object.freeze([
    {title: "The world", hours: 0, camera: [117, 18, 2.68], layers: ["facilities", "paths"]},
    {title: "The incident", hours: 24, camera: [121.7, 23.9, 1.34], layers: ["incidents", "radius"]},
    {title: "Exposure", hours: 24, camera: [123.1, 22.9, 1.37], layers: ["incidents", "facilities", "paths", "radius"]},
    {title: "Financial consequences", hours: 24, camera: [124, 22.4, 1.57], layers: ["facilities", "incidents", "finance"]},
    {title: "The decision", hours: 24, camera: [123, 22.8, 1.50], layers: ["facilities", "paths", "finance"]},
    {title: "Human review", hours: 48, camera: [118, 22.5, 1.85], layers: ["incidents", "facilities", "radius"]},
    {title: "Engineering", hours: 24, camera: [104, 23, 2.60], layers: ["incidents", "facilities", "paths"]},
    {title: "The outcome", hours: 384, camera: [120, 25, 2.71], layers: ["incidents", "facilities", "paths"]},
  ]);
  const PROFILES = Object.freeze({
    recruiter: [8, 10, 12, 11, 15, 13, 10, 11],
    engineering: [28, 35, 45, 42, 45, 34, 44, 27],
  });
  const CONTEXT_FIELDS = ["case", "hours", "site", "role", "mode", "model", "days", "stock", "capacity"];
  const EMPTY_GEO = Object.freeze({incident: null, locations: [], paths: [], finance: null, radius_km: 100});
  const SYSTEM_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)");
  const NUMBER = new Intl.NumberFormat("en-US");
  const USD = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD", minimumFractionDigits: 0, maximumFractionDigits: 2});
  const UTC_TIME = new Intl.DateTimeFormat("en-US", {year: "numeric", month: "short", day: "numeric",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23", timeZone: "UTC", timeZoneName: "short"});

  const amount = value => USD.format(value);
  const lots = value => `${NUMBER.format(value)} lots`;
  const summarize = values => values.join(" · ");
  const secondsLabel = value => {
    const seconds = Math.max(0, Math.floor(value));
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  };

  function element(tag, attributes = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attributes)) {
      if (value !== undefined && value !== null) node.setAttribute(key, String(value));
    }
    for (const child of children.flat()) {
      if (child !== undefined && child !== null) node.append(child instanceof Node ? child : String(child));
    }
    return node;
  }

  const paragraph = (text, small = false) => element("p", {class: small ? "story-small" : null}, text);
  const action = (text, onClick, pressed) => {
    const node = element("button", {type: "button", "aria-pressed": pressed}, text);
    node.addEventListener("click", onClick);
    return node;
  };

  function facts(entries) {
    return element("dl", {class: "story-facts"}, entries.map(([label, value, style]) =>
      element("div", {class: `story-fact${style ? ` story-${style}` : ""}`},
        element("dt", {}, label), element("dd", {}, value))));
  }

  function points(entries) {
    return element("ul", {class: "story-points"}, entries.map(item => element("li", {}, item)));
  }

  function chart(entries, name, formatter) {
    const maximum = Math.max(1, ...entries.map(entry => entry[1]));
    return element("div", {class: "story-chart", role: "group", "aria-label": name},
      entries.map(([label, value]) => element("div", {class: "story-chart-row"},
        element("span", {}, label), element("b", {}, formatter(value)),
        element("meter", {min: 0, max: maximum, value, "aria-label": `${label}: ${formatter(value)}`},
          formatter(value)))));
  }

  class Presentation {
    constructor(root) {
      this.root = root;
      const settings = JSON.parse(root.querySelector("[data-story-context]").content.textContent);
      this.context = Object.fromEntries(CONTEXT_FIELDS.filter(field => field in settings).map(field => [field, settings[field]]));
      this.globeRoot = root.querySelector("[data-geo-globe]");
      this.content = root.querySelector("[data-story-content]");
      this.heading = root.querySelector("#story-heading");
      this.indexLabel = root.querySelector("[data-story-index]");
      this.scopeLabel = root.querySelector("[data-story-time-scope]");
      this.announcement = root.querySelector("[data-story-announcement]");
      this.reference = root.querySelector("[data-story-map-ref]");
      this.playButton = root.querySelector("[data-story-play]");
      this.previous = root.querySelector("[data-story-previous]");
      this.next = root.querySelector("[data-story-next]");
      this.fullscreenButton = root.querySelector("[data-story-fullscreen]");
      this.profileSelector = root.querySelector("[data-story-pace]");
      this.motion = root.querySelector("[data-story-motion]");
      this.seek = root.querySelector("#story-progress");
      this.duration = root.querySelector("[data-story-duration]");
      this.stepButtons = Array.from(root.querySelectorAll("[data-story-step]"));
      this.profile = ["engineering", "long", "300"].includes(settings.length) ? "engineering" : "recruiter";
      this.profileSelector.value = this.profile;
      this.motion.checked = SYSTEM_MOTION.matches || ["reduce", "reduced", "off"].includes(settings.motion);
      this.scene = 0;
      this.seconds = 0;
      this.playing = false;
      this.pending = false;
      this.frame = 0;
      this.lastTick = null;
      this.decisionDays = 14;
      this.reviewHours = 48;
      this.decisionOverride = false;
      this.reviewOverride = false;
      this.root.dataset.reducedMotion = String(this.motion.checked);
      this.epoch = 0;
      this.controller = null;
      this.bind();
      this.mountMap();
      this.navigate(0);
    }

    async mountMap() {
      this.globe = await window.AtlasGeo?.mount(this.globeRoot, EMPTY_GEO);
      if (this.globe && this.loadedEpoch === this.epoch && this.geography) {
        this.mapScene(this.geography, false);
      }
    }

    bind() {
      this.stepButtons.forEach(button => button.addEventListener("click", () => {
        this.navigate(Number(button.dataset.storyStep));
      }));
      this.previous.addEventListener("click", () => this.navigate(this.scene - 1));
      this.next.addEventListener("click", () => this.navigate(this.scene + 1));
      this.playButton.addEventListener("click", () => this.togglePlayback());
      this.fullscreenButton.addEventListener("click", () => this.fullscreen());
      document.addEventListener("fullscreenchange", () => this.syncFullscreenButton());
      this.profileSelector.addEventListener("change", () => {
        this.profile = this.profileSelector.value;
        this.seconds = this.start(this.scene);
        this.updateClock();
      });
      this.motion.addEventListener("change", () => {
        this.root.dataset.reducedMotion = String(this.motion.checked);
        if (this.globe && this.loadedEpoch === this.epoch && this.geography) {
          this.mapScene(this.geography, false);
        }
      });
      this.seek.addEventListener("input", () => {
        this.duration.textContent = `${secondsLabel(this.seek.value)} / ${secondsLabel(this.total())}`;
      });
      this.seek.addEventListener("change", () => {
        const seconds = Number(this.seek.value);
        const index = this.stepFor(seconds);
        if (index !== this.scene) this.navigate(index, {seconds});
        else {
          this.seconds = seconds;
          this.updateClock();
        }
      });
      document.addEventListener("visibilitychange", () => {
        if (document.visibilityState === "hidden" && this.playing) this.setPlayback(false);
      });
      document.addEventListener("keydown", event => {
        if (event.key === "Escape" && this.root.dataset.stageExpanded === "true") {
          this.expandStage(false);
          return;
        }
        if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey ||
            event.target.closest("button, input, select, textarea, a, canvas, [contenteditable]")) return;
        const key = event.key.toLowerCase();
        if (key === "arrowright") this.navigate(this.scene + 1);
        else if (key === "arrowleft") this.navigate(this.scene - 1);
        else if (key === " " || key === "k") this.togglePlayback();
        else if (key === "f") this.fullscreen();
        else return;
        event.preventDefault();
      });
    }

    start(index) { return PROFILES[this.profile].slice(0, index).reduce((total, seconds) => total + seconds, 0); }
    total() { return this.start(SCENES.length); }

    stepFor(seconds) {
      return SCENES.findIndex((scene, index) => seconds < this.start(index + 1) || index === SCENES.length - 1);
    }

    updateClock() {
      this.seek.max = this.total();
      this.seek.value = Math.floor(this.seconds);
      this.duration.textContent = `${secondsLabel(this.seconds)} / ${secondsLabel(this.total())}`;
      this.seek.setAttribute("aria-valuetext", this.duration.textContent);
    }

    setPlayback(playing) {
      this.playing = playing;
      this.lastTick = null;
      this.playButton.textContent = playing ? "Pause" : "Play";
      if (playing) this.schedule();
      else if (this.frame) {
        cancelAnimationFrame(this.frame);
        this.frame = 0;
      }
    }

    togglePlayback() {
      if (this.playing) this.setPlayback(false);
      else {
        if (this.seconds >= this.total()) {
          this.decisionDays = 14;
          this.reviewHours = 48;
          this.decisionOverride = false;
          this.reviewOverride = false;
          this.navigate(0);
        }
        this.setPlayback(true);
      }
    }

    schedule() {
      if (!this.frame && this.playing && !this.pending) this.frame = requestAnimationFrame(time => this.tick(time));
    }

    tick(now) {
      this.frame = 0;
      if (!this.playing || this.pending) return;
      const elapsed = this.lastTick === null ? 0 : Math.min(.16, (now - this.lastTick) / 1000);
      this.lastTick = now;
      this.seconds = Math.min(this.seconds + elapsed, this.total());
      this.updateClock();
      if (this.seconds >= this.total()) {
        this.setPlayback(false);
        return;
      }
      const current = this.stepFor(this.seconds);
      if (current !== this.scene) {
        this.navigate(current, {seconds: this.seconds});
        return;
      }
      const dwell = this.seconds - this.start(current);
      if (dwell >= PROFILES[this.profile][current] * .55) {
        if (current === 4 && !this.decisionOverride && this.decisionDays === 14) {
          this.decisionDays = 6;
          this.load(4);
          return;
        }
        if (current === 5 && !this.reviewOverride && this.reviewHours === 48) {
          this.reviewHours = 384;
          this.load(5);
          return;
        }
      }
      this.schedule();
    }

    async fullscreen() {
      if (this.root.dataset.stageExpanded === "true") {
        this.expandStage(false);
        return;
      }
      try {
        if (document.fullscreenElement) await document.exitFullscreen();
        else if (document.fullscreenEnabled && this.root.requestFullscreen) {
          await Promise.race([this.root.requestFullscreen(),
            new Promise(resolve => setTimeout(resolve, 650))]);
          if (!document.fullscreenElement) this.expandStage(true);
        } else {
          this.expandStage(true);
        }
        this.syncFullscreenButton();
      } catch {
        this.expandStage(true);
      }
    }

    expandStage(active) {
      this.root.dataset.stageExpanded = String(active);
      this.syncFullscreenButton();
      this.announcement.textContent = active ? "Expanded presentation view." : "Normal presentation view.";
    }

    syncFullscreenButton() {
      const active = document.fullscreenElement === this.root || this.root.dataset.stageExpanded === "true";
      this.fullscreenButton.textContent = active ? "Exit fullscreen" : "Fullscreen";
      this.fullscreenButton.setAttribute("aria-pressed", String(active));
    }

    scopedQuery(index) {
      const scene = SCENES[index];
      return {...this.context, hours: index === 5 ? this.reviewHours : scene.hours,
        days: index === 4 ? this.decisionDays : this.context.days || 14};
    }

    localLink(path, query = this.scopedQuery(this.scene)) {
      return `${path}?${new URLSearchParams(query)}`;
    }

    navigate(index, options = {}) {
      if (index < 0 || index >= SCENES.length) return;
      const scene = SCENES[index];
      this.scene = index;
      this.seconds = options.seconds ?? this.start(index);
      this.root.dataset.storyScene = String(index);
      this.heading.textContent = scene.title;
      this.indexLabel.textContent = `Scene ${index + 1} of ${SCENES.length}`;
      this.stepButtons.forEach((button, position) => {
        if (position === index) button.setAttribute("aria-current", "step");
        else button.removeAttribute("aria-current");
      });
      this.previous.disabled = index === 0;
      this.next.disabled = index === SCENES.length - 1;
      this.updateClock();
      this.load(index);
    }

    async request(path, query, signal) {
      const result = await fetch(this.localLink(path, query), {signal, credentials: "same-origin"});
      if (!result.ok) throw new Error(`Scoped case request returned ${result.status}.`);
      return result.json();
    }

    async load(index) {
      this.controller?.abort();
      const epoch = ++this.epoch;
      const controller = new AbortController();
      this.controller = controller;
      this.pending = true;
      this.lastTick = null;
      const query = this.scopedQuery(index);
      this.scopeLabel.textContent = `T+${query.hours}h · exercise replay`;
      this.reference.textContent = "Loading selected case";
      this.content.setAttribute("aria-busy", "true");
      this.content.replaceChildren(paragraph("Loading scoped case data."));
      this.geography = null;
      this.globe?.setData(EMPTY_GEO);
      try {
        const [state, geography] = await Promise.all([
          this.request("/api/case", query, controller.signal),
          this.request("/api/geo", query, controller.signal),
        ]);
        if (epoch !== this.epoch) return;
        if (state.hours !== geography.hours || state.hours !== Number(query.hours) ||
            state.case.id !== geography.case || state.site.id !== geography.selected_site) {
          throw new Error("The case and geography responses have different scopes.");
        }
        this.loadedEpoch = epoch;
        // The case response is authoritative for every displayed financial
        // number, including the geographic overlay when imports change between GETs.
        const snapshot = {...geography, finance: state.plan};
        this.geography = snapshot;
        this.reference.textContent = state.case.title;
        this.content.replaceChildren(...this.sceneContent(index, state, snapshot));
        this.mapScene(snapshot);
        this.announcement.textContent = `${SCENES[index].title}, T+${query.hours}h. Case data loaded.`;
      } catch (error) {
        if (epoch !== this.epoch || error.name === "AbortError") return;
        this.reference.textContent = "Scoped case data unavailable";
        this.content.replaceChildren(
          paragraph(error.message),
          action("Retry scene", () => this.load(index)),
          element("a", {href: this.localLink("/", query)}, "Open the workspace for this checkpoint"),
        );
        this.announcement.textContent = "This scene could not load.";
        this.setPlayback(false);
      } finally {
        if (epoch === this.epoch) {
          this.pending = false;
          this.content.setAttribute("aria-busy", "false");
          this.schedule();
        }
      }
    }

    mapScene(geography, animate = true) {
      if (!this.globe) return;
      const scene = SCENES[this.scene];
      this.globe.setData(geography);
      for (const layer of ["incidents", "facilities", "paths", "radius", "finance"]) {
        this.globe.toggleLayer(layer, scene.layers.includes(layer));
      }
      const [longitude, latitude, distance] = scene.camera;
      this.globe.setView({longitude, latitude, distance}, animate && !this.motion.checked);
    }

    sceneContent(index, state, geo) {
      const plan = state.plan;
      const caseLink = (name, path = "/") => element("a", {href: this.localLink(path)}, name);
      const noModel = () => [paragraph("This site has evidence and dependency context. Its procurement model is unavailable."),
        element("a", {href: this.localLink("/story", {...this.scopedQuery(index), site: "fab-a"})}, "Present the modeled site")];
      switch (index) {
        case 0: {
          const count = geo.locations.filter(item => item.kind === "facility").length;
          return [
            paragraph("An earthquake alert is the start of a procurement decision. The first task is to see which business records could be relevant."),
            facts([["Exercise", state.case.title], ["Selected site", state.site.name], ["Fictional sites in scope", count],
              ["Availability", summarize([`T+${state.hours}h`, "offline case"])] ]),
            paragraph("The sphere uses Natural Earth land geometry. The simulated supplier network is scoped to the case.", true),
          ];
        }
        case 1: {
          if (!geo.incident) return [paragraph("The scoped case has no verified mapped origin at this checkpoint."), caseLink("Inspect the evidence")];
          const event = geo.incident;
          return [
            paragraph("A public earthquake record establishes a hazard near Taiwan. Supplier operating conditions remain unknown."),
            facts([["USGS report", `M ${event.magnitude.toFixed(1)}`, "warning"],
              ["Origin solution", `${event.latitude.toFixed(2)}° N · ${event.longitude.toFixed(2)}° E`],
              ["Origin solution time", UTC_TIME.format(new Date(event.effective_at))], ["Evidence cutoff", `T+${geo.hours}h`]]),
            paragraph("The map uses the origin solution available at this cutoff. Later revisions stay out of the scene.", true),
            element("a", {href: this.localLink("/global") + "#incident-source"}, "Open mapped evidence"),
          ];
        }
        case 2: {
          const screened = geo.locations.filter(item => item.within_screening_radius);
          const business = geo.dependencies.map(edge => `${edge.source_name} ${edge.kind} ${edge.target_name}`);
          return [
            paragraph(`Screen locations within ${geo.radius_km} km of the mapped origin, then follow the documented dependency chain.`),
            facts([["Locations inside screen", screened.length, "warning"], ["Case site", state.site.name]]),
            business.length ? points(business) : paragraph("No scoped business links are recorded for this site.", true),
            paragraph("Proximity is a screening measure. It does not confirm supplier downtime or a customer loss.", true),
            caseLink("Explore the dependency graph", "/ontology"),
          ];
        }
        case 3: {
          if (!plan) return noModel();
          return [
            paragraph("On-hand stock covers demand until inventory runs out. Each disruption scenario exposes a different number of unfilled lots."),
            chart(plan.scenarios.map(sample => [
              `${sample.days} days · ${Math.round(sample.weight * 100)}% weight`, sample.shortage,
            ]), "Shortage by modeled duration", lots),
            facts([["Starting inventory", lots(plan.stock)], ["Daily demand", `${lots(plan.assumptions.demand)}/day`],
              ["Contribution per missed lot", amount(plan.assumptions.margin)], ["Backup limit", lots(plan.capacity)]]),
            caseLink("Inspect simulation and sensitivity", "/lab"),
          ];
        }
        case 4: {
          if (!plan) return noModel();
          return [
            paragraph("Change only assumed disruption duration. The same versioned calculation reruns against the case inputs."),
            element("div", {class: "story-compare-controls", "aria-label": "Assumed outage"},
              [14, 6].map(days => action(`${days} days`, () => {
                this.decisionOverride = true;
                this.decisionDays = days;
                this.load(4);
              }, plan.days === days))),
            facts([["Recommended order", lots(plan.order), "emphasis"], ["Modeled savings", amount(plan.savings), "emphasis"]]),
            chart([["Expected cost without intervention", plan.baseline], ["Expected cost with recommendation", plan.cost]],
              "Modeled costs in USD", amount),
            paragraph(`${plan.days} assumed days · ${lots(plan.stock)} in stock · ${lots(plan.capacity)} backup capacity.`, true),
          ];
        }
        case 5: {
          const approval = state.approval;
          const status = approval.allowed ? "Eligible for review" : "Approval blocked";
          const accepted = state.operational_decision;
          return [
            paragraph("Reviewer judgment and source freshness control whether a simulated plan can be authorized."),
            element("div", {class: "story-cutoffs", "aria-label": "Compare approval checkpoints"},
              [[48, "T+48h · stale"], [384, "T+384h · restored"]].map(([hours, label]) => action(label, () => {
                this.reviewOverride = true;
                this.reviewHours = hours;
                this.load(5);
              }, state.hours === hours))),
            facts([["Approval gate", status, approval.allowed ? "emphasis" : "warning"],
              ["Operational authorization", accepted ? "Recorded" : "Unrecorded"]]),
            paragraph(approval.reason || "Fresh critical evidence makes a proposal eligible. A reviewer still has to accept it.", true),
            caseLink("Open the Decision Center", "/decisions"),
          ];
        }
        case 6:
          return this.engineering(state, geo);
        case 7: {
          const authorization = state.operational_decision;
          const outcome = state.outcomes?.[0];
          const current = authorization && state.decisions.find(item => item.id === authorization.proposal_id);
          return [
            paragraph("Return to the case with the recommendation, supporting evidence and open questions in view."),
            facts([["Authorized simulated decision", current?.snapshot?.plan ? lots(current.snapshot.plan.order) :
              authorization ? "Recorded" : "Unrecorded"], ["Evaluation result", outcome ? amount(outcome.evaluated_cost_usd) : "Outcome unrecorded"],
              ["Unresolved", "Actual supplier downtime and commercial loss"], ["Audit scope", `T+${state.hours}h · ${state.site.name}`]]),
            paragraph(outcome ? `This recorded exercise outcome used ${outcome.resulting_days} disruption days.` :
              "Use the workspace to record a review and a simulated follow-up for a reproducible outcome evaluation.", true),
            caseLink("Open evaluation", "/evaluation"),
            element("a", {href: this.localLink("/export.json")}, "Download scoped case JSON"),
          ];
        }
        default:
          return [];
      }
    }

    engineering(state, geo) {
      const layers = [
        ["Ingestion", `${state.sources.length} scoped source checks with independent health and provenance.`, ["incidents"]],
        ["Evidence", `${state.observations.length} available observations at T+${state.hours}h, with immutable evidence digests.`, ["incidents"]],
        ["Ontology", `${geo.dependencies.length} selected-site links, with source-scoped typed relationships.`, ["facilities", "paths"]],
        ["Financial logic", state.plan ? `The versioned model prices a shortage of ${lots(state.plan.shortage)} in the central case.` : "The selected site has no procurement model.", ["facilities", "finance"]],
        ["Optimization", state.plan ? `The solver chooses ${lots(state.plan.order)} for the currently scoped inputs.` : "The reviewer can switch to a modeled site.", ["finance", "facilities"]],
        ["Retrieval", "The local assistant cites time-scoped evidence and uses the deterministic financial functions for calculations.", ["incidents", "facilities"]],
        ["Human decision", `${state.decisions.length} proposal records are visible at this specific replay cutoff.`, ["facilities"]],
      ];
      const diagram = element("div", {class: "story-steps-diagram", "aria-label": "Application architecture"});
      const detail = element("p", {class: "story-steps-description", "aria-live": "polite"}, layers[0][1]);
      layers.forEach(([name, summary, mapLayers], index) => {
        diagram.append(action(name, () => {
          diagram.querySelectorAll("button").forEach((button, position) => {
            button.setAttribute("aria-pressed", String(index === position));
          });
          detail.textContent = summary;
          for (const item of ["incidents", "facilities", "paths", "radius", "finance"]) {
            this.globe?.toggleLayer(item, mapLayers.includes(item));
          }
        }, index === 0));
      });
      return [paragraph("Choose a layer to see the role it plays in the current case."), diagram, detail,
        element("a", {href: this.localLink("/investigate")}, "Open the local intelligence analyst")];
    }
  }

  window.addEventListener("DOMContentLoaded", () => {
    const root = document.querySelector("[data-story]");
    if (root) root.atlasStory = new Presentation(root);
  });
})();
