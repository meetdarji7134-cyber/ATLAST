/* Local ATLAS sphere and analytical map. No network tiles or external runtime. */
(() => {
  "use strict";

  const TAU = Math.PI * 2;
  const DEG = Math.PI / 180;
  const FOCAL = 1.98;
  const WORLD = Object.freeze({longitude: 117, latitude: 21, distance: 2.72});
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let landData;
  const clamp = (value, low, high) => Math.max(low, Math.min(value, high));
  const wrapLongitude = value => ((value + 180) % 360 + 360) % 360 - 180;
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

  function spherical(longitude, latitude, radius = 1) {
    const phi = latitude * DEG;
    const lambda = longitude * DEG;
    return [radius * Math.cos(phi) * Math.cos(lambda), radius * Math.sin(phi),
      radius * Math.cos(phi) * Math.sin(lambda)];
  }

  function coordinates(position) {
    return [Math.atan2(position[2], position[0]) / DEG,
      Math.atan2(position[1], Math.hypot(position[0], position[2])) / DEG];
  }

  function basis(view) {
    const lambda = view.longitude * DEG;
    const phi = view.latitude * DEG;
    return {
      front: spherical(view.longitude, view.latitude),
      right: [-Math.sin(lambda), 0, Math.cos(lambda)],
      up: [-Math.sin(phi) * Math.cos(lambda), Math.cos(phi), -Math.sin(phi) * Math.sin(lambda)],
    };
  }

  function landTexture(geometry) {
    if (!Array.isArray(geometry.polygons)) throw new Error("Local map data is invalid.");
    const tile = document.createElement("canvas");
    tile.width = 2048;
    tile.height = 1024;
    const ctx = tile.getContext("2d");
    ctx.fillStyle = "#102630";
    ctx.fillRect(0, 0, tile.width, tile.height);
    ctx.fillStyle = "#244753";
    ctx.strokeStyle = "#517582";
    ctx.lineWidth = .85;
    const uv = (longitude, latitude) =>
      [(longitude + 180) / 360 * tile.width, (90 - latitude) / 180 * tile.height];

    for (const polygon of geometry.polygons) {
      ctx.beginPath();
      for (const ring of polygon) {
        for (let point = 0; point < ring.length; point++) {
          const position = uv(...ring[point]);
          if (point === 0) ctx.moveTo(...position);
          else ctx.lineTo(...position);
        }
        ctx.closePath();
      }
      ctx.fill("evenodd");
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.strokeStyle = "rgba(166, 209, 215, .13)";
    ctx.lineWidth = 1;
    for (let lon = -150; lon <= 150; lon += 30) {
      ctx.moveTo(...uv(lon, 90));
      ctx.lineTo(...uv(lon, -90));
    }
    for (let lat = -60; lat <= 60; lat += 30) {
      ctx.moveTo(...uv(-180, lat));
      ctx.lineTo(...uv(180, lat));
    }
    ctx.stroke();
    return tile;
  }

  function shader(gl, kind, code) {
    const item = gl.createShader(kind);
    gl.shaderSource(item, code);
    gl.compileShader(item);
    if (!gl.getShaderParameter(item, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(item));
    return item;
  }

  function createSphere(canvas, tile, geography) {
    const gl = canvas.getContext("webgl", {alpha: true, antialias: true, depth: true});
    if (!gl) return null;
    const vertexSource = `
      attribute vec3 aPosition;
      attribute vec2 aUv;
      uniform vec3 uRight, uUp, uFront;
      uniform vec2 uScale;
      uniform float uDistance;
      varying vec3 vNormal;
      varying vec2 vUv;
      void main() {
        vNormal = vec3(dot(aPosition, uRight), dot(aPosition, uUp), dot(aPosition, uFront));
        vUv = aUv;
        float depth = uDistance - vNormal.z;
        gl_Position = vec4(vNormal.xy * uScale, depth - 0.15, depth);
      }`;
    const fragmentSource = `
      precision mediump float;
      uniform sampler2D uEarth;
      uniform bool uCoast;
      varying vec3 vNormal;
      varying vec2 vUv;
      void main() {
        vec3 normal = normalize(vNormal);
        vec3 ground = uCoast ? vec3(0.23, 0.36, 0.40) : texture2D(uEarth, vUv).rgb;
        vec3 sun = normalize(vec3(-0.52, 0.43, 0.73));
        float light = 0.45 + 0.67 * max(0.0, dot(normal, sun));
        float edge = pow(1.0 - max(0.0, normal.z), 3.1);
        vec3 rim = vec3(0.09, 0.21, 0.25) * edge;
        gl_FragColor = vec4(ground * light + rim, 1.0);
      }`;
    const program = gl.createProgram();
    gl.attachShader(program, shader(gl, gl.VERTEX_SHADER, vertexSource));
    gl.attachShader(program, shader(gl, gl.FRAGMENT_SHADER, fragmentSource));
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    const vertices = [];
    const indices = [];
    const stepsX = 120;
    const stepsY = 60;
    for (let y = 0; y <= stepsY; y++) {
      for (let x = 0; x <= stepsX; x++) {
        const uv = [x / stepsX, y / stepsY];
        vertices.push(...spherical(360 * uv[0] - 180, 90 - 180 * uv[1]), ...uv);
        if (x === stepsX || y === stepsY) continue;
        const first = y * (stepsX + 1) + x;
        const below = first + stepsX + 1;
        indices.push(first, first + 1, below, first + 1, below + 1, below);
      }
    }
    const vertexBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vertexBuffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(vertices), gl.STATIC_DRAW);
    const elementBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, elementBuffer);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(indices), gl.STATIC_DRAW);
    for (const [name, size, offset] of [["aPosition", 3, 0], ["aUv", 2, 12]]) {
      const attribute = gl.getAttribLocation(program, name);
      gl.vertexAttribPointer(attribute, size, gl.FLOAT, false, 20, offset);
      gl.enableVertexAttribArray(attribute);
    }
    const outlines = [];
    for (const polygon of geography.polygons) {
      for (const ring of polygon) {
        for (let edge = 1; edge < ring.length; edge++) {
          outlines.push(...spherical(...ring[edge - 1], 1.0015), 0, 0,
            ...spherical(...ring[edge], 1.0015), 0, 0);
        }
      }
    }
    const coastlineBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, coastlineBuffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(outlines), gl.STATIC_DRAW);
    const positionAttribute = gl.getAttribLocation(program, "aPosition");
    const uvAttribute = gl.getAttribLocation(program, "aUv");
    const texture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, tile);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.enable(gl.DEPTH_TEST);
    gl.clearColor(0, 0, 0, 0);
    const names = ["uRight", "uUp", "uFront", "uScale", "uDistance", "uCoast"];
    const uniforms = Object.fromEntries(names.map(name => [name, gl.getUniformLocation(program, name)]));

    return {
      draw(camera, axes) {
        gl.viewport(0, 0, canvas.width, canvas.height);
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        gl.uniform3fv(uniforms.uRight, axes.right);
        gl.uniform3fv(uniforms.uUp, axes.up);
        gl.uniform3fv(uniforms.uFront, axes.front);
        gl.uniform2f(uniforms.uScale, FOCAL * canvas.height / canvas.width, FOCAL);
        gl.uniform1f(uniforms.uDistance, camera.distance);
        gl.uniform1i(uniforms.uCoast, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, vertexBuffer);
        gl.vertexAttribPointer(positionAttribute, 3, gl.FLOAT, false, 20, 0);
        gl.vertexAttribPointer(uvAttribute, 2, gl.FLOAT, false, 20, 12);
        gl.drawElements(gl.TRIANGLES, indices.length, gl.UNSIGNED_SHORT, 0);
        gl.uniform1i(uniforms.uCoast, 1);
        gl.bindBuffer(gl.ARRAY_BUFFER, coastlineBuffer);
        gl.vertexAttribPointer(positionAttribute, 3, gl.FLOAT, false, 20, 0);
        gl.vertexAttribPointer(uvAttribute, 2, gl.FLOAT, false, 20, 12);
        gl.drawArrays(gl.LINES, 0, outlines.length / 5);
      },
      clear() { gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT); },
    };
  }

  function destination(longitude, latitude, km, bearing) {
    const angularDistance = km / 6371.0088;
    const lat = latitude * DEG;
    const target = Math.asin(Math.sin(lat) * Math.cos(angularDistance)
      + Math.cos(lat) * Math.sin(angularDistance) * Math.cos(bearing));
    const lon = longitude * DEG + Math.atan2(Math.sin(bearing) * Math.sin(angularDistance) * Math.cos(lat),
      Math.cos(angularDistance) - Math.sin(lat) * Math.sin(target));
    return [lon / DEG, target / DEG];
  }

  function routePoints(from, to) {
    const a = spherical(from.longitude, from.latitude);
    const b = spherical(to.longitude, to.latitude);
    const angle = Math.acos(clamp(dot(a, b), -1, 1));
    if (angle < 1e-8) return [];
    return Array.from({length: 45}, (_, index) => {
      const t = index / 44;
      const start = Math.sin((1 - t) * angle) / Math.sin(angle);
      const end = Math.sin(t * angle) / Math.sin(angle);
      const point = a.map((value, component) => start * value + end * b[component]);
      return {position: coordinates(point), altitude: .067 * Math.sin(Math.PI * t)};
    });
  }

  function mapFeatures(data) {
    const incident = data.incident ? {...data.incident, kind: "incident"} : null;
    return incident ? [incident, ...data.locations] : data.locations;
  }

  function equirectangularScale(camera, width, height) {
    const zoom = 1.72 / Math.max(.12, camera.distance - 1);
    return Math.min(width / 360, height / 180) * zoom;
  }

  function formatAmount(value) {
    return new Intl.NumberFormat("en-US", {style: "currency", currency: "USD",
      maximumFractionDigits: 0}).format(value);
  }

  class Globe {
    constructor(root, tile, payload, geography) {
      this.root = root;
      this.tile = tile;
      this.geography = geography;
      this.payload = payload;
      this.stage = root.querySelector("[data-map-stage]");
      this.surface = root.querySelector("#geo-webgl");
      this.overlay = root.querySelector("#geo-overlay");
      this.context = this.overlay.getContext("2d");
      this.camera = {...WORLD};
      this.mode = "3d";
      this.layers = {incidents: true, facilities: true, paths: true, radius: true, finance: false};
      this.points = [];
      this.frame = 0;
      this.animation = null;
      this.root.dataset.camera = "settled";
      this.pointer = null;
      this.activeMode = null;
      this.status = root.querySelector("#geo-engine");
      this.stageLabel = root.querySelector("#geo-view-mode");
      try {
        this.earth = createSphere(this.surface, this.tile, this.geography);
      } catch {
        this.earth = null;
      }
      this.mode = this.earth ? "3d" : "2d";
      this.stage.hidden = false;
      this.initialCamera();
      this.bind();
      this.setMode(this.mode);
      this.populateSearch();
      this.renderSoon();
    }

    initialCamera() {
      if (this.payload.selected_site === "fab-a") return;
      const site = mapFeatures(this.payload).find(item => item.site_id === this.payload.selected_site);
      if (site) this.camera = {longitude: site.longitude, latitude: site.latitude, distance: 1.35};
    }

    bind() {
      new ResizeObserver(() => this.renderSoon()).observe(this.stage);
      this.surface.addEventListener("webglcontextlost", event => {
        event.preventDefault();
        this.earth = null;
        this.setMode("2d");
      });
      this.surface.addEventListener("webglcontextrestored", () => {
        try { this.earth = createSphere(this.surface, this.tile, this.geography); }
        catch { this.earth = null; }
        this.setMode(this.earth ? "3d" : "2d");
      });
      this.surface.addEventListener("pointerdown", event => {
        this.pointer = {id: event.pointerId, x: event.clientX, y: event.clientY, moved: false};
        this.animation = null;
        this.root.dataset.camera = "settled";
        this.surface.setPointerCapture(event.pointerId);
      });
      this.surface.addEventListener("pointermove", event => {
        if (this.pointer?.id !== event.pointerId) return;
        const dx = event.clientX - this.pointer.x;
        const dy = event.clientY - this.pointer.y;
        this.pointer.moved ||= Math.abs(dx) + Math.abs(dy) > 2;
        this.pointer.x = event.clientX;
        this.pointer.y = event.clientY;
        const sensitivity = this.mode === "2d" ? 1 / equirectangularScale(this.camera, this.width, this.height)
          : .19 * Math.max(.13, this.camera.distance - 1);
        this.adjust(-dx * sensitivity, dy * sensitivity, 0);
      });
      this.surface.addEventListener("pointerup", event => {
        if (this.pointer?.id !== event.pointerId) return;
        if (!this.pointer.moved) this.chooseMarker(event.clientX, event.clientY);
        this.pointer = null;
      });
      this.surface.addEventListener("pointercancel", () => { this.pointer = null; });
      this.surface.addEventListener("wheel", event => {
        if (document.activeElement !== this.surface) return;
        event.preventDefault();
        this.adjust(0, 0, event.deltaY > 0 ? 1 : -1);
      }, {passive: false});
      this.surface.addEventListener("keydown", event => {
        const key = event.key;
        const movement = {ArrowLeft: [-8, 0, 0], ArrowRight: [8, 0, 0], ArrowUp: [0, 7, 0],
          ArrowDown: [0, -7, 0], "+": [0, 0, -1], "=": [0, 0, -1], "-": [0, 0, 1]}[key];
        if (movement) {
          event.preventDefault();
          this.adjust(...movement);
        } else if (key === "Home") {
          event.preventDefault();
          this.setView(WORLD);
        }
      });
      this.root.querySelectorAll("[data-map-mode]").forEach(button =>
        button.addEventListener("click", () => this.setMode(button.dataset.mapMode)));
      this.root.querySelectorAll("[data-map-zoom]").forEach(button =>
        button.addEventListener("click", () => this.adjust(0, 0, -Number(button.dataset.mapZoom))));
      this.root.querySelector("[data-map-reset]")?.addEventListener("click", () => this.setView(WORLD));
      this.root.querySelectorAll("[data-map-layer]").forEach(toggle =>
        toggle.addEventListener("change", () => this.toggleLayer(toggle.dataset.mapLayer, toggle.checked)));
      const focusButtons = this.root.closest("main")?.querySelectorAll("[data-focus]") || [];
      focusButtons.forEach(button => {
        button.hidden = false;
        button.addEventListener("click", () => {
          this.focus(button.dataset.focus);
          this.surface.focus({preventScroll: true});
          this.stage.scrollIntoView({block: "nearest"});
        });
      });
      this.root.querySelector("[data-geo-search-form]")?.addEventListener("submit", event => {
        event.preventDefault();
        const text = event.currentTarget.querySelector("input").value.trim();
        const label = text.toLocaleLowerCase();
        const features = mapFeatures(this.payload);
        const match = features.find(item => item.name.toLocaleLowerCase() === label)
          || features.find(item => label && item.name.toLocaleLowerCase().includes(label));
        if (match) {
          this.focus(match);
          return;
        }
        const values = text.split(",").map(value => value.trim());
        if (values.length === 2 && values.every(Boolean)) {
          const [latitude, longitude] = values.map(Number);
          if (Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180) {
            this.focus({longitude, latitude, name: "Entered coordinates"});
            return;
          }
        }
        this.say("No visible incident or location matches that search.");
      });
      this.root.querySelectorAll("[data-map-controls],[data-map-layers],[data-map-search]").forEach(node => {
        node.hidden = false;
      });
    }

    populateSearch() {
      const choices = this.root.querySelector("#geo-search-options");
      if (!choices) return;
      choices.replaceChildren(...mapFeatures(this.payload).map(item => {
        const option = document.createElement("option");
        option.value = item.name;
        return option;
      }));
    }

    setData(payload) {
      this.payload = payload;
      this.populateSearch();
      this.renderSoon();
    }

    setMode(mode) {
      const requested = mode === "3d" && this.earth ? "3d" : "2d";
      this.mode = requested;
      this.root.dataset.geoMode = requested;
      this.root.querySelectorAll("[data-map-mode]").forEach(button => {
        button.setAttribute("aria-pressed", String(button.dataset.mapMode === requested));
        if (button.dataset.mapMode === "3d") button.disabled = !this.earth;
      });
      if (this.stageLabel) this.stageLabel.textContent = requested === "3d" ? "WebGL globe" : "Analytical 2D map";
      this.say(requested === "3d" ? "Drag to rotate, or use arrow keys."
        : "Equirectangular view. Drag or use arrow keys to pan.");
      this.renderSoon();
    }

    say(text) { if (this.status) this.status.textContent = text; }

    toggleLayer(layer, visible) {
      if (!Object.hasOwn(this.layers, layer)) return;
      this.layers[layer] = Boolean(visible);
      const checkbox = this.root.querySelector(`[data-map-layer="${layer}"]`);
      if (checkbox) checkbox.checked = this.layers[layer];
      this.renderSoon();
    }

    setView(next, animate = true) {
      const camera = {
        longitude: wrapLongitude(next.longitude ?? this.camera.longitude),
        latitude: clamp(next.latitude ?? this.camera.latitude, -86, 86),
        distance: clamp(next.distance ?? this.camera.distance, 1.115, 4.55),
      };
      if (!animate || reducedMotion.matches) {
        this.camera = camera;
        this.animation = null;
        this.root.dataset.camera = "settled";
      } else {
        this.root.dataset.camera = "moving";
        this.animation = {start: performance.now(), from: {...this.camera}, to: camera};
      }
      this.renderSoon();
    }

    focus(target, options = {}) {
      const selected = typeof target === "string"
        ? mapFeatures(this.payload).find(item => item.id === target) : target;
      if (!selected) return false;
      this.setView({longitude: selected.longitude, latitude: selected.latitude,
        distance: options.distance ?? 1.28}, options.animate !== false);
      this.say(`Centered on ${selected.name || "selected coordinates"}.`);
      return true;
    }

    adjust(longitude, latitude, zoom) {
      const current = this.camera;
      const distance = zoom ? 1 + (current.distance - 1) * Math.pow(1.24, zoom) : current.distance;
      this.setView({longitude: current.longitude + longitude, latitude: current.latitude + latitude, distance}, false);
    }

    chooseMarker(clientX, clientY) {
      const rect = this.overlay.getBoundingClientRect();
      const x = clientX - rect.left;
      const y = clientY - rect.top;
      const hit = this.points.find(item => Math.hypot(item.x - x, item.y - y) < 14);
      if (!hit) return;
      const first = hit.features[0];
      if (hit.features.length > 1) {
        this.focus(first, {distance: 1.16});
        return;
      }
      if (first.site_id && first.site_id !== this.payload.selected_site) {
        const row = this.root.closest("main")?.querySelector(`[data-location="${first.id}"] a`);
        if (row) { row.click(); return; }
      }
      if (first.kind === "incident") {
        const source = document.querySelector("#incident-source");
        if (source) source.open = true;
      }
      this.focus(first);
    }

    renderSoon() {
      if (!this.frame) this.frame = requestAnimationFrame(time => this.paint(time));
    }

    paint(time) {
      this.frame = 0;
      if (this.animation) {
        const {start, from, to} = this.animation;
        const fraction = clamp((time - start) / 840, 0, 1);
        const ease = fraction < .5 ? 4 * fraction ** 3 : 1 - (-2 * fraction + 2) ** 3 / 2;
        this.camera = {
          longitude: wrapLongitude(from.longitude + wrapLongitude(to.longitude - from.longitude) * ease),
          latitude: from.latitude + (to.latitude - from.latitude) * ease,
          distance: from.distance + (to.distance - from.distance) * ease,
        };
        if (fraction === 1) {
          this.animation = null;
          this.root.dataset.camera = "settled";
        } else this.renderSoon();
      }
      this.width = this.stage.clientWidth;
      this.height = this.stage.clientHeight;
      if (this.width <= 0 || this.height <= 0) return;
      const pixelRatio = Math.min(1.75, window.devicePixelRatio || 1);
      const width = Math.round(this.width * pixelRatio);
      const height = Math.round(this.height * pixelRatio);
      for (const canvas of [this.surface, this.overlay]) {
        if (canvas.width !== width) canvas.width = width;
        if (canvas.height !== height) canvas.height = height;
      }
      const ctx = this.context;
      ctx.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
      ctx.clearRect(0, 0, this.width, this.height);
      if (this.mode === "3d" && this.earth) {
        this.axes = basis(this.camera);
        this.earth.draw(this.camera, this.axes);
      } else {
        if (this.activeMode !== this.mode) this.earth?.clear();
        this.drawFlat();
      }
      this.activeMode = this.mode;
      if (this.layers.radius) this.drawRadius();
      if (this.layers.paths) this.drawRoutes();
      this.drawMarkers();
    }

    drawFlat() {
      const scale = equirectangularScale(this.camera, this.width, this.height);
      const worldWidth = 360 * scale;
      const height = 180 * scale;
      const left = this.width / 2 - (180 + this.camera.longitude) * scale;
      const top = this.height / 2 - (90 - this.camera.latitude) * scale;
      for (let copy = -2; copy <= 2; copy++) this.context.drawImage(this.tile, left + copy * worldWidth, top, worldWidth, height);
    }

    project(longitude, latitude, altitude = 0) {
      if (this.mode === "2d") {
        const scale = equirectangularScale(this.camera, this.width, this.height);
        return [this.width / 2 + wrapLongitude(longitude - this.camera.longitude) * scale,
          this.height / 2 - (latitude - this.camera.latitude) * scale];
      }
      const point = spherical(longitude, latitude, 1 + altitude);
      const normal = dot(point, this.axes.front);
      if (normal <= 1 / this.camera.distance) return null;
      const scale = FOCAL * this.height / (2 * (this.camera.distance - normal));
      return [this.width / 2 + dot(point, this.axes.right) * scale,
        this.height / 2 - dot(point, this.axes.up) * scale];
    }

    stroke(line, color, width, dashed) {
      let previous = null;
      const ctx = this.context;
      ctx.beginPath();
      for (const item of line) {
        const point = this.project(...item.position, item.altitude ?? .002);
        if (!point) { previous = null; continue; }
        if (!previous || Math.abs(previous[0] - point[0]) > this.width * .48) ctx.moveTo(...point);
        else ctx.lineTo(...point);
        previous = point;
      }
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      ctx.setLineDash(dashed);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    drawRadius() {
      const event = this.payload.incident;
      if (!event || !this.layers.incidents) return;
      const line = Array.from({length: 73}, (_, index) => ({
        position: destination(event.longitude, event.latitude, this.payload.radius_km, index / 72 * TAU),
      }));
      this.stroke(line, "#ffbf7f", 1.5, [4, 3]);
    }

    drawRoutes() {
      const nodes = new Map(this.payload.locations.map(item => [item.id, item]));
      for (const route of this.payload.paths) {
        const start = nodes.get(route.from);
        const end = nodes.get(route.to);
        if (!start || !end) continue;
        this.stroke(routePoints(start, end), "#70d0c3", 1.4, [5, 5]);
      }
    }

    drawMarkers() {
      const ctx = this.context;
      const layers = this.layers;
      const icons = {incident: "#ffbf82", facility: "#7ae5d1", public: "#adc4e4", alternative: "#aba4fa"};
      const visible = mapFeatures(this.payload)
        .filter(feature => feature.kind === "incident" ? layers.incidents : layers.facilities)
        .map(feature => ({feature, point: this.project(feature.longitude, feature.latitude, .003)}))
        .filter(({point}) => point && point[0] >= 8 && point[0] <= this.width - 8
          && point[1] >= 8 && point[1] <= this.height - 8);
      const groups = [];
      const protectedPoint = feature => feature.kind === "incident" ||
        (layers.finance && feature.site_id === this.payload.selected_site);
      for (const {feature, point} of visible) {
        const clustered = groups.find(previous => !protectedPoint(feature)
          && !protectedPoint(previous.features[0])
          && Math.hypot(previous.x - point[0], previous.y - point[1]) < 16);
        if (clustered) clustered.features.push(feature);
        else groups.push({x: point[0], y: point[1], features: [feature]});
      }
      this.points = groups;
      const labels = this.root.closest(".world-page") ? [] : null;
      const ordered = labels && this.payload.selected_site ? [...groups].sort((a, b) =>
        Number(b.features[0].site_id === this.payload.selected_site) -
        Number(a.features[0].site_id === this.payload.selected_site)) : groups;
      for (const {x, y, features} of ordered) {
        const item = features[0];
        const current = item.site_id === this.payload.selected_site;
        const incident = item.kind === "incident";
        const cluster = features.length > 1;
        const color = icons[item.kind] || icons.facility;
        ctx.beginPath();
        ctx.arc(x, y, cluster ? 8 : current || incident ? 6 : 4, 0, TAU);
        ctx.fillStyle = cluster ? "#1d4650" : color;
        ctx.fill();
        ctx.lineWidth = 1;
        ctx.strokeStyle = cluster ? color : "#081116";
        ctx.stroke();
        if (cluster) {
          ctx.font = "600 10px ui-sans-serif, sans-serif";
          ctx.fillStyle = "#f2fcfc";
          ctx.textAlign = "center";
          ctx.fillText(String(features.length), x, y + 3.5);
          ctx.textAlign = "left";
          continue;
        }
        const local = this.camera.distance < 1.85;
        if (incident || current || local) {
          this.drawLabel(item.name, x, y, color, incident, labels);
        }
        if (layers.finance && current && this.payload.finance) {
          this.drawLabel(`${formatAmount(this.payload.finance.cost)} plan`, x, y + 20, color, false);
        }
      }
    }

    drawLabel(name, x, y, color, incident, labels = null) {
      const ctx = this.context;
      ctx.font = "600 11px ui-sans-serif, sans-serif";
      const width = ctx.measureText(name).width;
      const left = x + width + 21 < this.width ? x + 10 : x - width - 14;
      const baseline = y + (incident ? 3 : -8);
      if (labels) {
        const box = {left: left - 4, top: baseline - 11, right: left + width + 4, bottom: baseline + 4};
        if (box.left < 0 || labels.some(other => other.left < box.right && other.right > box.left &&
            other.top < box.bottom && other.bottom > box.top)) return;
        labels.push(box);
      }
      ctx.fillStyle = "rgba(9, 18, 25, .94)";
      ctx.fillRect(left - 4, baseline - 11, width + 8, 15);
      ctx.fillStyle = color;
      ctx.fillText(name, left, baseline);
    }
  }

  async function mount(root, suppliedPayload) {
    if (root.atlasGeo) return root.atlasGeo;
    const inline = root.querySelector("[data-map-payload]");
    const payload = suppliedPayload || JSON.parse(inline.content.textContent);
    try {
      landData ||= fetch("/static/earth-land.json").then(response => {
        if (!response.ok) throw new Error("Map data unavailable.");
        return response.json();
      });
      const geography = await landData;
      const tile = landTexture(geography);
      root.atlasGeo = new Globe(root, tile, payload, geography);
      root.dispatchEvent(new CustomEvent("atlas-geo-ready"));
      return root.atlasGeo;
    } catch {
      const status = root.querySelector("#geo-engine");
      if (status) status.textContent = "Interactive map unavailable. Location and exposure records remain below.";
      return null;
    }
  }

  window.AtlasGeo = {mount};
  window.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-geo-globe][data-auto-mount]").forEach(root => mount(root));
  });
})();
