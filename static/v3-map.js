import {fieldLayers} from "./field.js";
/** ATLAS offline cartography. */
const DEG = Math.PI / 180;
const TAU = 2 * Math.PI;
const WIDTH = 2048;
const HEIGHT = 1024;
const INITIAL = Object.freeze({ longitude: 9, latitude: 24, zoom: 1 });
const ZOOMS = { globe: 1, country: 13, region: 6, city: 310, feature: 530 };
const MAX_ZOOM = 900;
const PLACES = [
  ["portugal", "Portugal", -8, 39.6, "country"],
  ["netherlands", "Netherlands", 5.45, 52.15, "country"],
  ["lisbon", "Lisbon", -9.1393, 38.7223, "city", "portugal"],
  ["porto", "Porto", -8.6109, 41.1496, "city", "portugal"],
  ["faro", "Faro", -7.9308, 37.0194, "city", "portugal"],
  ["rotterdam", "Rotterdam", 4.4792, 51.9225, "city", "netherlands"],
  ["amsterdam", "Amsterdam", 4.9041, 52.3676, "city", "netherlands"],
  ["eindhoven", "Eindhoven", 5.4697, 51.4416, "city", "netherlands"],
].map(([id, name, longitude, latitude, kind, countryId]) =>
  ({ id, name, longitude, latitude, coordinates: [longitude, latitude], kind, countryId }));
const PRIORITY = { event: 3, country: 2, city: 1, feature: 0 };
const STYLES = {
  dark: {
    ocean: "#13212f", map: "#10171e", land: ["#475d6a", "#4a5f69", "#516473", "#465a66"],
    shore: "#7190a3", border: "#738a97", grid: "#405568", oceanLabel: "#8da6aa", name: "#c6d3cf",
    focus: "#b8d7e8", event: "#a1c6d7", critical: "#e07b70", city: "#bdd3db", feature: "#9fb7ba",
    synthetic: "#dba85b", marker: "#152023", label: "#182428", highlight: "rgba(184,215,232,.17)",
    urban: "rgba(186,210,212,.15)", urbanEdge: "rgba(186,210,212,.28)",
  },
  light: {
    ocean: "#bdcfd6", map: "#d6dfe1", land: ["#d4d9cc", "#d9ddd0", "#d6dace", "#d0d7ca"],
    shore: "#7f9495", border: "#9eaea5", grid: "#a4b8c1", oceanLabel: "#4d666c", name: "#465654",
    focus: "#236680", event: "#315c70", critical: "#a93430", city: "#28586d", feature: "#516e74",
    synthetic: "#905b13", marker: "#e9eeeb", label: "#eef2ef", highlight: "rgba(39,105,135,.18)",
    urban: "rgba(62,90,93,.14)", urbanEdge: "rgba(62,90,93,.24)",
  },
};
const OCEANS = [
  [-43, 21, "NORTH ATLANTIC"], [-21, -32, "SOUTH ATLANTIC"],
  [-135, 19, "PACIFIC OCEAN"], [79, -28, "INDIAN OCEAN"],
  [159, 16, "PACIFIC OCEAN"], [12, 37, "MEDITERRANEAN SEA"],
];
const ICONS = {
  plus: "M5 12h14M12 5v14",
  minus: "M5 12h14",
  reset: "M3 9V4h5M3 4l4 4m14 7v5h-5m5 0-4-4M9 4h6a5 5 0 0 1 5 5v3M4 12v3a5 5 0 0 0 5 5h6",
  layers: "m12 3 9 5-9 5-9-5 9-5ZM3 12l9 5 9-5M3 16l9 5 9-5",
  places: "M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0ZM12 7a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z",
  compass: "m12 2 5.6 18.1-5.6-3.4-5.6 3.4L12 2Z",
};
let geographyRequest;
const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
const wrap = value => ((value + 180) % 360 + 360) % 360 - 180;
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

function vector(longitude, latitude) {
  const lambda = longitude * DEG;
  const phi = latitude * DEG;
  return [Math.cos(phi) * Math.cos(lambda), Math.sin(phi), Math.cos(phi) * Math.sin(lambda)];
}

function basis(longitude, latitude) {
  const lambda = longitude * DEG;
  const phi = latitude * DEG;
  return [vector(longitude, latitude), [-Math.sin(lambda), 0, Math.cos(lambda)],
    [-Math.sin(phi) * Math.cos(lambda), Math.cos(phi), -Math.sin(phi) * Math.sin(lambda)]];
}

function coordinate(point) {
  return [Math.atan2(point[2], point[0]) / DEG, Math.atan2(point[1], Math.hypot(point[0], point[2])) / DEG];
}

// Blend regional longitude correction in gradually to keep the map continuous.
function flatScale(width, height, camera) {
  const y = Math.min(width / 360, height / 180) * camera.zoom;
  const blend = clamp((camera.zoom - 1) / 3, 0, 1);
  const ratio = Math.max(.3, Math.cos(camera.latitude * DEG));
  return [y * (1 + (ratio - 1) * blend * blend * (3 - 2 * blend)), y];
}

// Great-circle camera interpolation, with stable handling of antipodes.
function flightPoint(from, to, fraction) {
  const a = vector(from.longitude, from.latitude);
  const b = vector(to.longitude, to.latitude);
  const angle = Math.acos(clamp(dot(a,b), -1, 1));
  const sine = Math.sin(angle);
  if (Math.abs(sine) < 1e-6) return [wrap(from.longitude + wrap(to.longitude - from.longitude) * fraction),
    from.latitude + (to.latitude - from.latitude) * fraction];
  const left = Math.sin((1-fraction)*angle)/sine;
  const right = Math.sin(fraction*angle)/sine;
  const [lon,lat] = coordinate(a.map((v,i)=>left*v + right*b[i]));
  return [lon,clamp(lat,-86,86)];
}

function normalizeFeature(item, kind) {
  if (!item || typeof item.id !== "string" || typeof item.name !== "string") return null;
  const [longitude, latitude] = item.coordinates ?? [item.longitude, item.latitude];
  if (!Number.isFinite(longitude) || !Number.isFinite(latitude) || Math.abs(longitude) > 180 || Math.abs(latitude) > 90) return null;
  return { ...item, longitude, latitude, coordinates: [longitude, latitude], kind: item.kind ?? kind,
    countryId: item.countryId ?? item.country_id };
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("width", "16");
  svg.setAttribute("height", "16");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", ICONS[name]);
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "1.6");
  path.setAttribute("stroke-linecap", "round");
  path.setAttribute("stroke-linejoin", "round");
  svg.append(path);
  return svg;
}

function button(text, fn, glyph) {
  const node = element("button", "v3-map-control", glyph ? "" : text);
  node.type = "button";
  node.title = text;
  node.setAttribute("aria-label", text);
  if (glyph) node.append(icon(glyph));
  node.addEventListener("click", fn);
  return node;
}

function boundaryPath(context, country, project) {
  context.beginPath();
  for (const ring of country.rings) {
    let previous = null;
    for (const point of ring) {
      const projected = project(...point);
      if (!projected) {
        previous = null;
        continue;
      }
      if (previous) context.lineTo(...projected);
      else context.moveTo(...projected);
      previous = projected;
    }
    if (previous) context.closePath();
  }
}

function tile(geography, palette, boundaries) {
  const surface = element("canvas");
  surface.width = WIDTH;
  surface.height = HEIGHT;
  const context = surface.getContext("2d");
  context.fillStyle = palette.ocean;
  context.fillRect(0, 0, WIDTH, HEIGHT);
  const project = (lon, lat) => [(lon + 180) / 360 * WIDTH, (90 - lat) / 180 * HEIGHT];
  const countries = geography.layers["110"];
  for (const country of countries) {
    boundaryPath(context, country, project);
    context.fillStyle = palette.land[boundaries ? (country.tone + 7) % palette.land.length : 0];
    context.fill("evenodd");
  }
  if (boundaries) {
    context.strokeStyle = palette.border;
    context.lineWidth = .85;
    for (const country of countries) {
      boundaryPath(context, country, project);
      context.stroke();
    }
  }
  context.beginPath();
  context.strokeStyle = palette.grid;
  context.lineWidth = .66;
  context.globalAlpha = .48;
  for (let lon = -180; lon <= 180; lon += 15) {
    context.moveTo(...project(lon, -90));
    context.lineTo(...project(lon, 90));
  }
  for (let lat = -75; lat <= 75; lat += 15) {
    context.moveTo(...project(-180, lat));
    context.lineTo(...project(180, lat));
  }
  context.stroke();
  return surface;
}

function createGlobe(surface) {
  const gl = surface.getContext("webgl", { alpha: true, antialias: false, depth: false, powerPreference: "low-power" });
  if (!gl) return null;
  const sources = [
    [gl.VERTEX_SHADER, `attribute vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }`],
    [gl.FRAGMENT_SHADER, `
      precision highp float;
      uniform vec2 size;
      uniform float radius;
      uniform vec3 front, right, up;
      uniform sampler2D earth;
      uniform bool silver;
      void main() {
        vec2 screen = (gl_FragCoord.xy - size * .5) / radius;
        float lengthSquared = dot(screen, screen);
        // The atmosphere, geography and marker projection share the same limb.
        float radial = sqrt(lengthSquared);
        if (radial > 1.12) discard;
        vec3 sun = normalize(vec3(-.66,.59,.58));
        float facing = clamp(.62 + dot(screen,sun.xy)*.46, .12, 1.);
        vec3 air = silver ? vec3(.27,.48,.62) : vec3(.54,.79,1.);
        if (radial > 1.) {
          float height = radial - 1.;
          float halo = .32*exp(-height*43.) + .42*exp(-height*radius*.69);
          float opacity = halo*facing*(1.-smoothstep(.075,.12,height));
          gl_FragColor = vec4(air * opacity,opacity);
          return;
        }
        float z = sqrt(max(0., 1. - lengthSquared));
        vec3 local = vec3(screen, z);
        vec3 world = normalize(screen.x * right + screen.y * up + z * front);
        vec2 uv = vec2(.5 + atan(world.z, world.x) / 6.28318531, acos(clamp(world.y, -1., 1.)) / 3.14159265);
        vec3 ground = texture2D(earth, uv).rgb;
        float diffuse = smoothstep(-.38,.97,dot(local,sun));
        float shading = silver ? .76 + .30*diffuse : .38 + .79*diffuse;
        float rim = pow(max(0.,1.-z),3.);
        vec3 color = ground * shading;
        // Reduce highlights over land to keep labels readable.
        float water = silver ? 0. : 1.-smoothstep(.14,.31,ground.g);
        vec3 halfVector = normalize(sun + vec3(0.,0.,1.));
        float specular = pow(max(0.,dot(local,halfVector)),18.);
        color += air * (.11*water*specular + .42*rim*facing);
        color = mix(color,air,.56*facing*smoothstep(1.-1.65/radius,1.,radial));
        gl_FragColor = vec4(color,1.);
      }`],
  ];
  const program = gl.createProgram();
  for (const [kind, source] of sources) {
    const shader = gl.createShader(kind);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  const buffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program, "p");
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
  gl.enableVertexAttribArray(position);
  const uniforms = Object.fromEntries(["size", "radius", "front", "right", "up", "earth", "silver"]
    .map(name => [name, gl.getUniformLocation(program, name)]));
  const texture = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, texture);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.uniform1i(uniforms.earth, 0);
  return {
    upload(image) { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image); },
    paint(axes, radius, ratio, silver) {
      gl.viewport(0, 0, surface.width, surface.height);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniform2f(uniforms.size, surface.width, surface.height);
      gl.uniform1f(uniforms.radius, radius * ratio);
      gl.uniform3fv(uniforms.front, axes[0]);
      gl.uniform3fv(uniforms.right, axes[1]);
      gl.uniform3fv(uniforms.up, axes[2]);
      gl.uniform1i(uniforms.silver, silver ? 1 : 0);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
    destroy() {
      gl.deleteTexture(texture);
      gl.deleteBuffer(buffer);
      gl.deleteProgram(program);
    },
  };
}

function contains(country, longitude, latitude) {
  let inside = false;
  for (const ring of country.rings) {
    let intersection = false;
    for (let first = 0, previous = ring.length - 1; first < ring.length; previous = first++) {
      const [x1, y1] = ring[first];
      const [x0, y0] = ring[previous];
      if ((y1 > latitude) !== (y0 > latitude) &&
          longitude < (x0 - x1) * (latitude - y1) / (y0 - y1) + x1) intersection = !intersection;
    }
    if (intersection) inside = !inside;
  }
  return inside;
}

function addRingBounds(country) {
  const ringBounds = country.rings.map(ring => {
    let west = Infinity;
    let east = -Infinity;
    let south = Infinity;
    let north = -Infinity;
    for (const [longitude, latitude] of ring) {
      west = Math.min(west, longitude);
      east = Math.max(east, longitude);
      south = Math.min(south, latitude);
      north = Math.max(north, latitude);
    }
    return { west, east, south, north };
  });
  return { ...country, ringBounds };
}

function slug(value) {
  return value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}

class AtlasMap {
  constructor(host, geography, options) {
    this.host = host;
    this.geography = geography;
    this.options = options;
    this.camera = { ...INITIAL };
    this.layers = { events: true, locations: true, boundaries: true, links: true };
    this.mode = "3d";
    this.data = { events: [], locations: [], links: [] };
    this.locations = PLACES;
    this.theme = options.theme === "light" ? "light" : "dark";
    this.media = matchMedia("(prefers-reduced-motion: reduce)");
    this.cancellation = new AbortController();
    this.tiles = new Map();
    this.groups = [];
    this.stage = element("div", "v3-map-stage");
    this.stage.tabIndex = 0;
    this.stage.setAttribute("aria-label", "Interactive world map. Arrow keys pan, plus and minus zoom, Home resets.");
    this.stage.role = "region";
    this.surface = element("canvas", "v3-map-globe");
    this.overlay = element("canvas", "v3-map-overlay");
    this.surface.setAttribute("aria-hidden", "true");
    this.overlay.setAttribute("aria-hidden", "true");
    this.stage.append(this.surface, this.overlay);
    this.locationStatus = element("div", "v3-map-coordinate");
    this.locationStatus.setAttribute("aria-hidden", "true");
    this.mapScale = element("div", "v3-map-scale");
    this.mapScale.setAttribute("aria-hidden", "true");
    this.announcement = element("span", "v3-map-sr");
    this.announcement.setAttribute("role", "status");
    this.peek = element("div","atlas-peek");
    this.peek.hidden = true;
    this.peek.setAttribute("aria-hidden","true");
    this.stage.append(this.peek);
    this.host.classList.add("v3-map-host");
    this.host.dataset.theme = this.theme;
    this.host.replaceChildren(this.stage, this.locationStatus, this.mapScale, this.announcement);
    this.palette = STYLES[this.theme];
    this.context = this.overlay.getContext("2d");
    try { this.globe = createGlobe(this.surface); } catch { this.globe = null; }
    this.mode = this.globe ? "3d" : "2d";
    if (options.toolbar !== false) this.buildToolbar();
    this.buildAttribution();
    this.field=fieldLayers(this,geography.regions||{},element,button,contains);
    this.bind();
    this.setMode(this.mode);
    this.setData(options.data ?? {});
    if (this.mode === "3d" && !this.media.matches && !document.hidden && !this.selected) {
      this.camera = { longitude: -37, latitude: 12, zoom: .83 };
      this.animate(INITIAL, 2100);
    }
  }

  buildToolbar() {
    const row = element("div", "v3-map-controls");
    const mode = element("div", "v3-map-control-group");
    this.globeButton = button("Globe", () => this.setMode("3d"));
    this.flatButton = button("Map", () => this.setMode("2d"));
    mode.append(this.globeButton, this.flatButton);

    const controls = element("div", "v3-map-control-group");
    controls.append(button("Zoom in", () => this.zoom(1), "plus"), button("Zoom out", () => this.zoom(-1), "minus"),
      button("Reset map view", () => this.reset(true), "reset"));

    const layers = element("div", "v3-map-control-group");
    this.layerBox = element("fieldset", "v3-map-popover");
    this.layerBox.hidden = true;
    this.layerBox.append(element("legend", "", "Map layers"));
    this.fields = {};
    for (const [key, label] of Object.entries({ events: "Events", locations: "Places", boundaries: "Borders", links: "Connections" })) {
      const field = element("label");
      const checkbox = element("input");
      checkbox.type = "checkbox";
      checkbox.checked = this.layers[key];
      checkbox.addEventListener("change", () => this.setLayer(key, checkbox.checked));
      field.append(checkbox, document.createTextNode(label));
      this.layerBox.append(field);
      this.fields[key] = checkbox;
    }
    const layerButton = button("Map layers", () => this.toggle(this.layerBox, layerButton), "layers");
    this.layerButton = layerButton;
    layerButton.setAttribute("aria-expanded", "false");
    layers.append(layerButton, this.layerBox);
    const picker = element("div", "v3-map-control-group");
    const box = element("div", "v3-map-popover v3-map-location-picker");
    box.hidden = true;
    const label = element("label", "", "Map locations");
    this.select = element("select");
    this.select.size = 7;
    label.append(this.select);
    this.select.addEventListener("dblclick", () => this.chooseFromList());
    this.select.addEventListener("keydown", (event) => {
      if (event.key === "Enter") this.chooseFromList();
    });
    const open = button("Open selected location", () => this.chooseFromList());
    box.append(label, open);
    const placeButton = button("Map locations", () => this.toggle(box, placeButton), "places");
    placeButton.setAttribute("aria-expanded", "false");
    picker.append(placeButton, box);
    this.placeBox = box;
    this.placeButton = placeButton;
    row.append(mode, controls, layers, picker);
    this.tourButton=button("Play tour",()=>this.tourTimer?this.stopTour():this.playTour());
    this.tourButton.classList.add("atlas-tour");
    this.host.append(row,this.tourButton);
    const cancel=e=>{if(!this.tourButton.contains(e.target))this.stopTour()};
    for(const type of ["pointerdown","keydown","wheel"])document.addEventListener(type,cancel,{capture:true,passive:true,signal:this.cancellation.signal});
    document.addEventListener("visibilitychange",()=>{if(document.hidden)this.stopTour()},{signal:this.cancellation.signal});
  }

  stopTour(){
    if(!this.tourTimer)return;
    clearTimeout(this.tourTimer);
    this.tourTimer=null;
    this.animation=null;
    this.tourButton.textContent="Play tour";
    this.tourButton.setAttribute("aria-label","Play tour");
    this.tourButton.title="Play tour";
    this.requestPaint();
  }

  playTour(){
    const stops=["portugal","netherlands","baltimore-channel-restoration-2024","myanmar-earthquake-2025"]
      .map(id=>this.points.get(id)).filter(Boolean);
    let index=0;
    const advance=()=>{
      if(index>=stops.length || !this.stage.clientWidth || document.hidden){this.stopTour();return}
      const stop=stops[index++];
      this.tourButton.textContent="Stop tour · "+index+"/"+stops.length;
      this.tourButton.title="Stop tour";
      this.tourButton.setAttribute("aria-label","Stop tour");
      this.selectFeature(stop);
      this.tourTimer=setTimeout(advance,4200);
    };
    advance();
  }

  toggle(box, trigger) {
    const open = box.hidden;
    if(open)this.field?.close();
    for (const [other, button] of [[this.layerBox, this.layerButton], [this.placeBox, this.placeButton]]) {
      other.hidden = true;
      button.setAttribute("aria-expanded", "false");
    }
    box.hidden = !open;
    trigger.setAttribute("aria-expanded", String(open));
    if (open) box.querySelector("input,select")?.focus();
  }

  buildAttribution() {
    const source = element("div", "v3-map-attribution");
    source.append(icon("compass"));
    const link = element("a", "", "Natural Earth");
    link.href = "https://www.naturalearthdata.com/about/terms-of-use/";
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    const note = this.geography.layers["110"].length ? "Boundary reference" : "Boundaries unavailable";
    source.append(element("span", "", note), link);
    this.host.append(source);
  }

  bind() {
    const signal = this.cancellation.signal;
    const listen = (node, name, handler, options = {}) =>
      node.addEventListener(name, handler, { ...options, signal });
    listen(this.stage, "pointerdown", (event) => {
      if (event.button !== 0 || this.pointer) return;
      this.clearPreview();
      this.pointer = { id: event.pointerId, startX: event.clientX, startY: event.clientY, x: event.clientX, y: event.clientY, moved: false };
      this.animation = null;
      this.stage.setPointerCapture(event.pointerId);
    });
    listen(this.stage, "pointerleave", () => this.clearPreview());
    listen(this.stage, "pointermove", (event) => {
      const pointer = this.pointer;
      if (!pointer) {
        if(event.pointerType !== "touch" && !this.animation)this.preview(event);
        return;
      }
      if (pointer.id !== event.pointerId) return;
      pointer.moved ||= Math.hypot(event.clientX - pointer.startX, event.clientY - pointer.startY) > 4;
      if (!pointer.moved) return;
      this.stage.classList.add("v3-map-dragging");
      this.pan(event.clientX - pointer.x, event.clientY - pointer.y);
      pointer.x = event.clientX;
      pointer.y = event.clientY;
    });
    listen(this.stage, "pointerup", (event) => {
      if (this.pointer?.id !== event.pointerId) return;
      const moved = this.pointer.moved;
      this.release();
      if (!moved) this.pick(event);
      else this.changed();
    });
    listen(this.stage, "pointercancel", (event) => {
      if (event.pointerId === this.pointer?.id) this.release();
    });
    listen(this.stage, "lostpointercapture", (event) => {
      if (event.pointerId === this.pointer?.id) this.release();
    });
    listen(this.stage, "wheel", (event) => {
      if (event.ctrlKey || event.metaKey || event.deltaY === 0) return;
      event.preventDefault();
      this.animation = null;
      this.clearPreview();
      const zoom = clamp(this.camera.zoom * Math.exp(clamp(-event.deltaY / 460, -.5, .5)), .65, MAX_ZOOM);
      if(this.mode==="2d" && this.flatX) this.zoomAt(...this.pointAt(event),zoom);
      else this.camera.zoom=zoom;
      this.changed();
      this.requestPaint();
    }, { passive: false });
    listen(this.stage, "keydown", (event) => {
      const pan = { ArrowLeft: [40, 0], ArrowRight: [-40, 0], ArrowUp: [0, 40], ArrowDown: [0, -40] }[event.key];
      if (pan) { this.pan(...pan); this.changed(); }
      else if (event.key === "+" || event.key === "=") this.zoom(1);
      else if (event.key === "-") this.zoom(-1);
      else if (event.key === "Home") this.reset(true);
      else return;
      event.preventDefault();
    });
    listen(this.host, "keydown", (event) => {
      if (event.key !== "Escape") return;
      this.clearPreview();
      this.field?.close();
      if (this.layerBox && !this.layerBox.hidden) {
        this.toggle(this.layerBox, this.layerButton);
        this.layerButton.focus();
      } else if (this.placeBox && !this.placeBox.hidden) {
        this.toggle(this.placeBox, this.placeButton);
        this.placeButton.focus();
      }
    });
    listen(this.surface, "webglcontextlost", (event) => {
      event.preventDefault();
      this.globe = null;
      this.setMode("2d");
      this.announce("Globe renderer unavailable. The offline map remains available.");
    });
    listen(this.surface, "webglcontextrestored", () => {
      try { this.globe = createGlobe(this.surface); } catch { this.globe = null; }
      this.uploadedTile = null;
      this.updateButtons();
    });
    listen(this.media, "change", () => {
      if (!this.media.matches) return;
      if (this.animation) this.camera = { ...this.animation.to };
      this.animation = null;
      this.pulseStart = null;
      this.changed();
      this.requestPaint();
    });
    listen(document, "visibilitychange", () => {
      if (document.hidden) {
        if (this.frame) cancelAnimationFrame(this.frame);
        this.frame = 0;
      } else this.requestPaint();
    });
    this.observer = new ResizeObserver(() => this.requestPaint());
    this.observer.observe(this.stage);
  }

  clearPreview(){
    this.peek.hidden=true;
    this.stage.classList.remove("v3-map-target");
  }

  preview(event) {
    const hit = this.hitAt(event);
    if (!hit) return this.clearPreview();
    const row = hit.members[0], count = hit.members.length;
    const tag = count>1 ? count+" nearby · zoom in" :
      row.kind==="event" ? (row.classification==="synthetic"?"Exercise":"Public event") : row.kind;
    const title = hit.members.slice(0,3).map(item=>item.name).join(" · ")+(count>3?" …":"");
    const stamp = String(row.available_at || "").slice(0,10);
    this.stage.classList.add("v3-map-target");
    const key=tag+title+stamp;
    if(this.previewKey!==key) {
      this.previewKey=key;
      this.peek.replaceChildren(element("small","",tag+(count===1&&stamp?" · "+stamp:"")),element("strong","",title));
    }
    this.peek.hidden=false;
    const {offsetWidth:w,offsetHeight:h}=this.peek;
    this.peek.style.left=clamp(hit.x-w/2,6,this.width-w-6)+"px";
    this.peek.style.top=(hit.y>h+24?hit.y-h-17:hit.y+17)+"px";
  }

  zoomAt(x,y,zoom) {
    const anchor=this.inverse(x,y);
    this.camera.zoom=zoom;
    const [,sy]=flatScale(this.width,this.height,this.camera);
    if(anchor)this.camera.latitude=clamp(anchor[1]+(y-this.height/2)/sy,-86,86);
    [this.flatX,this.flatY]=flatScale(this.width,this.height,this.camera);
    if(anchor)this.camera.longitude=wrap(anchor[0]-(x-this.width/2)/this.flatX);
  }

  release() {
    this.pointer = null;
    this.stage.classList.remove("v3-map-dragging");
  }

  pan(dx, dy) {
    this.animation = null;
    if(this.mode==="2d" && this.flatX){
      this.camera.longitude=wrap(this.camera.longitude-dx/this.flatX);
      this.camera.latitude=clamp(this.camera.latitude+dy/this.flatY,-86,86);
      this.requestPaint();
      return;
    }
    const scale = (this.radius || 220) * DEG;
    this.camera.longitude = wrap(this.camera.longitude - dx / (scale * Math.max(.28, Math.cos(this.camera.latitude * DEG))));
    this.camera.latitude = clamp(this.camera.latitude + dy / scale, -86, 86);
    this.requestPaint();
  }

  getState() {
    return { mode: this.mode, theme: this.theme, ...this.camera, selectedId: this.selected?.id ?? null,
      layers: { ...this.layers }, availableModes: this.globe ? ["3d", "2d"] : ["2d"] };
  }

  changed() {
    if (this.locationStatus) {
      const { longitude, latitude } = this.camera;
      const number = (value, suffix) => `${Math.abs(value).toFixed(2)}° ${suffix}`;
      this.locationStatus.textContent = `${number(latitude, latitude < 0 ? "S" : "N")}   ${number(longitude, longitude < 0 ? "W" : "E")}`;
    }
    this.options.onChange?.(this.getState());
  }

  announce(text) {
    this.announcement.textContent = text;
  }

  setData({ events = [], locations = [], links = [], selectedId = null } = {}) {
    this.clearPreview();
    this.data = {
      events: events.map(item => normalizeFeature(item, "event")).filter(Boolean),
      links: links.filter(item => typeof item === "object" && item !== null),
    };
    const input = locations.map(item => normalizeFeature(item, "feature")).filter(Boolean);
    const extras = new Map(PLACES.map(item => [item.id, item]));
    for (const item of input) extras.set(item.id, item);
    this.locations = [...extras.values()];
    this.points = new Map([...this.locations, ...this.data.events].map(item => [item.id, item]));
    const previous = this.selected?.id;
    this.selected = this.points.get(selectedId) ?? (selectedId === previous ? this.selected : null);
    if (previous !== this.selected?.id) this.pulseStart = this.selected ? performance.now() : null;
    this.refreshPicker();
    this.requestPaint();
  }

  refreshPicker() {
    if (!this.select) return;
    const selected = this.select.value;
    const options = [];
    for (const row of [...this.locations, ...this.data.events].slice(0, 400)) {
      const item = element("option", "", row.name);
      item.value = row.id;
      options.push(item);
    }
    this.select.replaceChildren(...options);
    if ([...this.select.options].some(item => item.value === selected)) this.select.value = selected;
  }

  chooseFromList() {
    const selected = this.points.get(this.select.value);
    if (selected) {
      this.selectFeature(selected);
      this.toggle(this.placeBox, this.placeButton);
      this.stage.focus();
    }
  }

  updateButtons() {
    if (!this.globeButton) return;
    this.globeButton.disabled = !this.globe;
    this.globeButton.setAttribute("aria-pressed", String(this.mode === "3d"));
    this.flatButton.setAttribute("aria-pressed", String(this.mode === "2d"));
  }

  setMode(mode) {
    if (!["3d", "2d"].includes(mode)) return this.mode;
    this.clearPreview();
    this.mode = mode === "3d" && this.globe ? "3d" : "2d";
    this.host.dataset.mode = this.mode;
    this.surface.hidden = this.mode === "2d";
    this.updateButtons();
    this.requestPaint();
    this.changed();
    return this.mode;
  }

  setTheme(theme) {
    if (!(theme in STYLES) || theme === this.theme) return;
    this.theme = theme;
    this.host.dataset.theme = theme;
    this.palette = STYLES[theme];
    this.requestPaint();
    this.changed();
  }

  setLayer(name, enabled) {
    if (!(name in this.layers)) return;
    this.layers[name] = Boolean(enabled);
    if (this.fields?.[name]) this.fields[name].checked = Boolean(enabled);
    this.requestPaint();
    this.changed();
  }

  zoom(direction) {
    this.animation = null;
    this.camera.zoom = clamp(this.camera.zoom * (direction > 0 ? 1.45 : 1 / 1.45), .65, MAX_ZOOM);
    this.requestPaint();
    this.changed();
  }

  reset(userInitiated = false) {
    this.field?.stop();this.field?.close();
    this.selected = null;
    this.animate(INITIAL);
    if (userInitiated) this.options.onReset?.();
    this.announce("World map reset.");
  }

  focus(target, { zoom, select = true } = {}) {
    const found = typeof target === "string" ? this.points.get(target) : target;
    if (!found) return false;
    const item = normalizeFeature({ ...found, id: found.id ?? "", name: found.name ?? "Location" }, "feature");
    if (!item) return false;
    const level = item.code==="USA" && zoom==="country" ? 2.8 : typeof zoom === "number" ? zoom : ZOOMS[zoom ?? item.kind] ?? ZOOMS.region;
    if (select && item.id) {
      this.selected = item;
      this.pulseStart = performance.now();
    }
    this.animate({ longitude: item.longitude, latitude: clamp(item.latitude, -86, 86), zoom: clamp(level, .65, MAX_ZOOM) });
    return true;
  }

  animate(camera, duration) {
    this.clearPreview();
    if (this.media.matches || document.hidden) {
      this.animation = null;
      this.camera = { ...camera };
      this.changed();
    } else {
      const from = { ...this.camera };
      const separation = Math.acos(clamp(dot(vector(from.longitude, from.latitude),
        vector(camera.longitude, camera.latitude)), -1, 1));
      const climb = Math.log(Math.max(1, Math.min(camera.zoom, from.zoom) * separation / .82));
      const travel = Math.abs(Math.log(camera.zoom / from.zoom)) + separation + climb;
      this.animation = { from, to: { ...camera }, start: performance.now(), climb,
        duration: duration ?? clamp(610 + travel * 132, 610, 1740) };
      if (this.selected) this.pulseStart = this.animation.start + this.animation.duration;
    }
    this.requestPaint();
  }

  requestPaint() {
    if (this.frame || document.hidden) return;
    this.frame = requestAnimationFrame((now) => {
      this.frame = 0;
      this.paint(now);
    });
  }

  project(longitude, latitude) {
    const { camera, radius, width, height } = this;
    if (this.mode === "2d") {
      return [width / 2 + wrap(longitude - camera.longitude) * this.flatX,
        height / 2 - (latitude - camera.latitude) * this.flatY];
    }
    const point = vector(longitude, latitude);
    if (dot(point, this.axes[0]) < 0) return null;
    return [width / 2 + dot(point, this.axes[1]) * radius, height / 2 - dot(point, this.axes[2]) * radius];
  }

  inverse(x, y) {
    if (this.mode === "2d") {
      const lat=this.camera.latitude-(y-this.height/2)/this.flatY;
      if(Math.abs(lat)>90)return null;
      return [wrap(this.camera.longitude+(x-this.width/2)/this.flatX),lat];
    }
    const px = (x - this.width / 2) / this.radius;
    const py = (this.height / 2 - y) / this.radius;
    const squared = px * px + py * py;
    if (squared > 1) return null;
    return coordinate(this.axes[0].map((value, index) => value * Math.sqrt(1 - squared)
      + px * this.axes[1][index] + py * this.axes[2][index]));
  }

  pointAt(event) {
    const rect = this.stage.getBoundingClientRect();
    return [event.clientX - rect.left, event.clientY - rect.top];
  }

  hitAt(event) {
    const [x, y] = this.pointAt(event);
    return [...this.groups].reverse().find(group => {
      if (Math.hypot(group.x - x, group.y - y) <= 16) return true;
      const label = group.label;
      return label && x >= label.left && x <= label.right && y >= label.top && y <= label.bottom;
    });
  }

  pick(event) {
    if(this.field?.pick(event))return;
    const group = this.hitAt(event);
    if (group) {
      if (group.members.length === 1) {
        this.selectFeature(group.members[0]);
      } else {
        const [longitude, latitude] = this.inverse(group.x, group.y) ?? group.members[0].coordinates;
        this.focus({ longitude, latitude }, { zoom: Math.min(MAX_ZOOM, this.camera.zoom * 3), select: false });
        this.announce(`${group.members.length} nearby locations. Map zoomed in.`);
      }
      return;
    }
    if (!this.layers.boundaries) return;
    const coordinates = this.inverse(...this.pointAt(event));
    if (!coordinates) return;
    const country = this.currentCountries.find(row => contains(row, ...coordinates));
    if (!country) return;
    const existing = this.locations.find(row => row.kind === "country" && row.name === country.name);
    if (existing) return this.selectFeature(existing);
    // Frame the clicked landmass instead of zooming into an arbitrary point on its coast.
    const island = country.ringBounds.find(box => coordinates[0] >= box.west && coordinates[0] <= box.east &&
      coordinates[1] >= box.south && coordinates[1] <= box.north);
    let zoom = ZOOMS.country, center = coordinates;
    if (island) {
      const latitude = (island.south + island.north) / 2;
      center = [(island.east + island.west) / 2, latitude];
      const dx = (island.east - island.west) * Math.max(.3, Math.cos(latitude * DEG));
      const dy = island.north - island.south;
      const scale = this.mode === "3d" ? Math.min(this.width,this.height)*.477*DEG :
        Math.min(this.width / 360,this.height / 180);
      zoom = clamp(.68 * Math.min(this.width / dx,this.height / dy) / scale,1,16);
    }
    this.selectFeature({id:slug(country.name), name:country.name, coordinates:center,
      kind:"country", code:country.code,frameZoom:zoom},zoom);
  }

  selectFeature(item, zoom) {
    this.selected = item;
    this.focus(item, { zoom: zoom ?? (item.kind === "event" ? "region" : item.kind) });
    this.announce(`${item.name} selected.`);
    this.options.onSelect?.(item);
    this.refreshPicker();
  }

  loadTile() {
    const key = `${this.theme}/${this.layers.boundaries}`;
    if (!this.tiles.has(key)) this.tiles.set(key, tile(this.geography, this.palette, this.layers.boundaries));
    const image = this.satelliteTexture || this.tiles.get(key);
    if (this.globe && this.uploadedTile !== image) {
      this.globe.upload(image);
      this.uploadedTile = image;
    }
    return image;
  }

  paint(now) {
    if (!this.context || !this.stage.clientWidth || !this.stage.clientHeight) return;
    if (this.animation) {
      const { from, to, start, duration, climb } = this.animation;
      const progress = clamp((now - start) / duration, 0, 1);
      const eased = progress * progress * (3 - 2 * progress);
      // Ease out to geographic context before closing in on the destination.
      const steering = clamp((eased - .1) / .8, 0, 1);
      const turn = steering * steering * (3 - 2 * steering);
      const [longitude,latitude] = this.mode==="3d" ? flightPoint(from,to,turn) :
        [wrap(from.longitude + wrap(to.longitude - from.longitude) * turn),from.latitude+(to.latitude-from.latitude)*turn];
      this.camera = {
        longitude,latitude,
        zoom: Math.max(Math.min(.82,from.zoom,to.zoom),from.zoom * (to.zoom / from.zoom) ** eased * Math.exp(-4 * climb * eased * (1-eased))),
      };
      if (progress === 1) {
        this.animation = null;
        this.changed();
      } else this.requestPaint();
    }
    const { stage, context } = this;
    this.width = stage.clientWidth;
    this.height = stage.clientHeight;
    if (!this.width || !this.height) return;
    const ratio = Math.min(1.65, devicePixelRatio || 1);
    const physicalWidth = Math.round(this.width * ratio);
    const physicalHeight = Math.round(this.height * ratio);
    for (const canvas of [this.overlay, this.surface]) {
      if (canvas.width !== physicalWidth) canvas.width = physicalWidth;
      if (canvas.height !== physicalHeight) canvas.height = physicalHeight;
    }
    this.radius = Math.min(this.width, this.height) * .477 * this.camera.zoom;
    this.axes = basis(this.camera.longitude, this.camera.latitude);
    [this.flatX,this.flatY]=flatScale(this.width,this.height,this.camera);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, this.width, this.height);
    const image = this.loadTile();
    if (this.mode === "3d" && this.globe) this.globe.paint(this.axes, this.radius, ratio, this.theme === "light");
    else this.paintFlat(image);
    this.field?.basemap();
    this.paintDetail();
    this.field?.draw();
    this.paintLinks();
    this.paintMarkers(now);
    this.paintNames();
    const center = vector(this.camera.longitude, this.camera.latitude);
    const scalePoint = this.inverse(this.width / 2 + 55, this.height / 2);
    if (scalePoint) {
      const length = 6371.009 * Math.acos(clamp(dot(center, vector(...scalePoint)), -1, 1));
      this.mapScale.textContent = `${Math.round(length)} km`;
    }
  }

  paintFlat(image) {
    const { context, width, height, camera, flatX, flatY } = this;
    const left = width / 2 - (camera.longitude + 180) * flatX;
    const top = height / 2 - (90 - camera.latitude) * flatY;
    const world = 360 * flatX;
    context.fillStyle = this.palette.map;
    context.fillRect(0, 0, width, height);
    for (let position = left - world; position < width; position += world) {
      context.drawImage(image, position, top, world, 180 * flatY);
    }
  }

  paintDetail() {
    const { context, palette, camera, width, height } = this;
    const detailed = new Map(this.geography.layers["50"].map(row => [row.code, row]));
    if (camera.zoom > 30) {
      for (const row of this.geography.layers["10"]) detailed.set(row.code, row);
    }
    const global = this.geography.layers["110"];
    this.currentCountries = camera.zoom > 4 ? global.map(row => detailed.get(row.code) ?? row) : global;

    const countryCode = this.selected?.code ??
      (this.selected?.id === "portugal" ? "PRT" : this.selected?.id === "netherlands" ? "NLD" : "");
    if(this.satelliteTexture){
      if(this.layers.boundaries)this.paintSatelliteBorders(countryCode);
      return;
    }
    if (camera.zoom > 4 && (this.mode === "2d" || this.radius > Math.hypot(width, height) / 2)) {
      this.paintCountryVectors(countryCode);
      return;
    }
    if (!this.layers.boundaries) return;
    const country = this.currentCountries.find(item => item.code === countryCode);
    if (country) {
      boundaryPath(context, country, (lon, lat) => this.project(lon, lat));
      context.fillStyle = palette.highlight;
      context.strokeStyle = palette.focus;
      context.lineWidth = 1.1;
      context.fill("evenodd");
      context.stroke();
    }
  }

  // Keep country edges registered to the exact same projection used by picking.
  // Never close a clipped path across the globe limb or the flat-map seam.
  paintSatelliteBorders(code) {
    const c=this.context;
    c.save();
    c.lineJoin="round";
    const key=[this.mode,this.width,this.height,this.camera.longitude,this.camera.latitude,this.camera.zoom,code].join("/");
    if(this.borderCache?.key!==key)this.borderCache={key};
    const trace=selected=>{
      if(this.borderCache[selected])return this.borderCache[selected];
      const path=typeof Path2D==="function"?new Path2D():c;
      if(path===c)c.beginPath();
      for(const row of this.currentCountries) {
        if((row.code===code)!==selected) continue;
        for(let j=0;j<row.rings.length;j++) {
          const box=row.ringBounds[j];
          if(this.mode==="2d" && (box.south>this.camera.latitude+this.height/(2*this.flatY) ||
            box.north<this.camera.latitude-this.height/(2*this.flatY)))continue;
          let last=null;
          for(const point of row.rings[j]) {
            const xy=this.project(...point);
            if(xy){
              if(!last || (this.mode==="2d" && Math.abs(last[0]-xy[0])>180*this.flatX)) path.moveTo(...xy);
              else path.lineTo(...xy);
            }
            last=xy;
          }
        }
      }
      if(path!==c)this.borderCache[selected]=path;
      return path;
    };
    let current=trace(false);
    const stroke=()=>current===c?c.stroke():c.stroke(current);
    const alpha=clamp(.24+this.camera.zoom*.052,.25,.72);
    c.strokeStyle="rgba(5,16,25,"+alpha*.75+")";
    c.lineWidth=1.9;
    stroke();
    c.strokeStyle="rgba(230,241,250,"+alpha+")";
    c.lineWidth=.8;
    stroke();
    if(code){
      current=trace(true);
      c.lineWidth=4;
      c.strokeStyle="#0614219c";
      stroke();
      c.strokeStyle="#aef1ff";
      c.lineWidth=1.9;
      stroke();
    }
    c.restore();
  }

  paintCountryVectors(countryCode) {
    const { context, palette, camera, width, height } = this;
    const samples = [[0, 0], [width / 2, 0], [width, 0], [0, height / 2], [width, height / 2],
      [0, height], [width / 2, height], [width, height]]
      .map(point => this.inverse(...point))
      .filter(Boolean);
    if (!samples.length) return;
    const longitude = samples.map(point => wrap(point[0] - camera.longitude));
    const latitude = samples.map(point => point[1]);
    const west = Math.min(...longitude) - 3 + camera.longitude;
    const east = Math.max(...longitude) + 3 + camera.longitude;
    const south = Math.min(...latitude) - 3;
    const north = Math.max(...latitude) + 3;
    const ocean = context.createLinearGradient(0, 0, width, height);
    ocean.addColorStop(0, palette.ocean);
    ocean.addColorStop(1, this.theme === "dark" ? "#0b141e" : "#a8c1ca");
    context.fillStyle = ocean;
    context.fillRect(0, 0, width, height);
    for (const row of this.currentCountries) {
      const rings = row.rings.filter((ring, index) => {
        const box = row.ringBounds[index];
        return box.north >= south && box.south <= north && [-360, 0, 360].some(
          offset => box.east + offset >= west && box.west + offset <= east);
      });
      if (!rings.length) continue;
      boundaryPath(context, { rings }, (lon, lat) => this.project(lon, lat));
      context.fillStyle = palette.land[this.layers.boundaries ? (row.tone + 7) % palette.land.length : 0];
      context.fill("evenodd");
      context.lineWidth = row.code === countryCode ? 1.2 : .9;
      context.strokeStyle = this.layers.boundaries ? palette.border : palette.land[0];
      context.stroke();
      if (this.layers.boundaries && row.code === countryCode) {
        const land = context.createLinearGradient(0,0,width,height);
        land.addColorStop(0,this.theme === "dark" ? "rgba(187,222,239,.34)" : "rgba(46,116,160,.31)");
        land.addColorStop(1,palette.highlight);
        context.fillStyle = land;
        context.strokeStyle = palette.focus;
        context.shadowColor = this.theme === "dark" ? "#07121f" : "#6a8088";
        context.shadowBlur = 14;
        context.shadowOffsetY = 5;
        context.fill("evenodd");
        context.stroke();
        context.shadowBlur = 0;
        context.shadowOffsetY = 0;
        context.shadowColor = "transparent";
      }
    }
    if (camera.zoom > 45 && this.layers.boundaries) {
      context.fillStyle = palette.urban;
      context.strokeStyle = palette.urbanEdge;
      context.lineWidth = .7;
      for (const area of this.geography.urban) {
        const box = area.ringBounds[0];
        if (box.north < south || box.south > north || box.west > east || box.east < west) continue;
        boundaryPath(context, area, (lon, lat) => this.project(lon, lat));
        context.fill("evenodd");
        context.stroke();
      }
    }
    context.beginPath();
    const gap = camera.zoom > 170 ? .1 : camera.zoom > 29 ? .5 : 2;
    const spacing = Math.max(gap / 2, (east - west) / 24);
    const line = (start, finish, point) => {
      for (let value = start, first = true; value <= finish + spacing; value += spacing) {
        const projected = this.project(...point(Math.min(value, finish)));
        if (!projected) { first = true; continue; }
        if (first) context.moveTo(...projected);
        else context.lineTo(...projected);
        first = false;
      }
    };
    for (let lon = Math.ceil(west / gap) * gap; lon < east; lon += gap) {
      line(Math.max(-90, south), Math.min(90, north), lat => [lon, lat]);
    }
    for (let lat = Math.ceil(Math.max(-90, south) / gap) * gap; lat < Math.min(90, north); lat += gap) {
      line(west, east, lon => [lon, lat]);
    }
    context.strokeStyle = palette.grid;
    context.globalAlpha = .24;
    context.lineWidth = .7;
    context.stroke();
    context.globalAlpha = 1;
  }

  paintNames() {
    const { palette, camera, width, height } = this;
    const font = "600 10px system-ui, sans-serif";
    for (const candidate of OCEANS) {
      if (camera.zoom > 6) break;
      const result = this.project(candidate[0], candidate[1]);
      if (result) this.drawText(candidate[2], result[0], result[1], palette.oceanLabel, font, false);
    }
    for (const item of this.geography.layers["110"]) {
      const prominence = camera.zoom < 1.8 ? 2 : camera.zoom < 4 ? 3 : 5;
      if (item.rank > prominence || ["PRT", "NLD"].includes(item.code) || this.selected?.code === item.code) continue;
      const point = this.project(...item.label);
      if (!point || point[0] < 40 || point[0] > width - 40 || point[1] < 25 || point[1] > height - 25) continue;
      this.drawText(item.name, point[0], point[1], palette.name, "550 11px system-ui, sans-serif", false);
    }
  }

  paintLinks() {
    if (!this.layers.links || !this.points) return;
    const { context, palette } = this;
    context.beginPath();
    context.strokeStyle = palette.focus;
    context.globalAlpha = .33;
    context.lineWidth = 1;
    context.setLineDash([2, 3]);
    for (const link of this.data.links) {
      const from = this.points.get(link.from);
      const to = this.points.get(link.to);
      if (!from || !to) continue;
      const start = this.project(...from.coordinates);
      const end = this.project(...to.coordinates);
      if (!start || !end || Math.abs(start[0] - end[0]) > this.width * .8) continue;
      context.moveTo(...start);
      context.lineTo(...end);
    }
    context.stroke();
    context.setLineDash([]);
    context.globalAlpha = 1;
  }

  paintMarkers(now) {
    const { context, palette, camera, selected, width, height } = this;
    const places = this.layers.locations ? this.locations.filter(item =>
      item.kind === "country" || camera.zoom > (item.kind === "city" ? 3 : 15) || item.id === selected?.id) : [];
    if (this.layers.locations && selected?.kind === "country" && !this.points.has(selected.id)) places.push(selected);
    const events = this.layers.events ? this.data.events : [];
    const sorted = [...places, ...events].sort((a, b) =>
      Number(b.id === selected?.id) - Number(a.id === selected?.id) ||
      (PRIORITY[b.kind] ?? 0) - (PRIORITY[a.kind] ?? 0));
    const groups = [];
    const cells = new Map();
    const grid = 22;
    for (const item of sorted) {
      const point = this.project(...item.coordinates);
      if (!point || point[0] < 8 || point[0] > width - 8 || point[1] < 8 || point[1] > height - 8) continue;
      const [x, y] = point;
      const cellX = Math.floor(x / grid);
      const cellY = Math.floor(y / grid);
      let match;
      for (let col = cellX - 1; col <= cellX + 1 && !match; col++) {
        for (let row = cellY - 1; row <= cellY + 1 && !match; row++) {
          match = cells.get(`${col}/${row}`)?.find(group =>
            !group.selected && item.id !== selected?.id && group.members[0].kind === item.kind &&
            Math.hypot(group.x - x, group.y - y) < grid);
        }
      }
      if (match) match.members.push(item);
      else {
        const group = { x, y, members: [item], selected: item.id === selected?.id };
        const key = `${cellX}/${cellY}`;
        if (!cells.has(key)) cells.set(key, []);
        cells.get(key).push(group);
        groups.push(group);
      }
    }
    this.groups = groups;
    const selectedGroup = groups.find(group => group.selected);
    const ordered = selectedGroup ? [selectedGroup, ...groups.filter(group => !group.selected)] : groups;
    this.labels = [];
    for (const group of ordered) {
      const { x, y, members } = group;
      const item = members[0];
      const many = members.length > 1;
      const color = group.selected ? palette.focus : item.kind === "event" ?
        (item.classification === "synthetic" ? palette.synthetic :
          String(item.severity).toLowerCase() === "critical" ? palette.critical : palette.event)
        : item.kind === "feature" ? palette.feature : palette.city;
      const size = many ? Math.min(11, 6 + Math.log2(members.length)) : group.selected ? 6 : item.kind === "event" ? 4 : 3.5;
      context.beginPath();
      context.arc(x, y, size, 0, TAU);
      context.fillStyle = item.kind === "event" && !many ? color : palette.marker;
      context.strokeStyle = color;
      context.lineWidth = item.kind === "event" ? 1 : 1.5;
      context.fill();
      context.stroke();
      if (group.selected) {
        context.beginPath();
        context.arc(x, y, size + 4, 0, TAU);
        context.lineWidth = 1;
        context.stroke();
        if (!this.animation && !this.media.matches && this.pulseStart != null) {
          const elapsed = now - this.pulseStart;
          if (elapsed >= 0 && elapsed < 1560) {
            const phase = elapsed % 780 / 780;
            context.globalAlpha = .85 * (1-phase);
            context.beginPath();
            context.arc(x,y,size+5+phase*20,0,TAU);
            context.stroke();
            context.globalAlpha = 1;
            this.requestPaint();
          } else this.pulseStart = null;
        }
      }
      if (many) {
        context.font = "600 10px system-ui, sans-serif";
        context.fillStyle = color;
        context.textAlign = "center";
        context.textBaseline = "middle";
        context.fillText(String(members.length), x, y);
        continue;
      }
      const named = group.selected || item.kind === "country" || camera.zoom > (item.kind === "city" ? 4 : 11) ||
        (item.kind === "event" && camera.zoom > 1.8);
      if (named) group.label = this.drawText(item.name, x + size + 7, y, color,
        "600 11px system-ui, sans-serif", true);
    }
  }

  drawText(text, x, y, color, font, frame) {
    const { context } = this;
    context.font = font;
    const budget = Math.min(206, this.width * .56);
    let title = text;
    while (title.length > 1 && context.measureText(title).width > budget) title = title.slice(0, -2) + "…";
    const width = context.measureText(title).width;
    const box = { left: frame ? x - 4 : x - width / 2, right: frame ? x + width + 4 : x + width / 2,
      top: y - 8, bottom: y + 8 };
    if (box.left < 0 || box.right > this.width || box.top < 0 || box.bottom > this.height ||
        this.labels.some(boxesOverlap)) return null;
    this.labels.push(box);
    if (frame) {
      context.fillStyle = this.palette.label;
      context.fillRect(box.left, box.top, box.right - box.left, 16);
    }
    context.fillStyle = color;
    context.textAlign = frame ? "left" : "center";
    context.textBaseline = "middle";
    if(!frame&&this.satelliteTexture){
      context.save();
      context.strokeStyle="#091222e0";
      context.lineWidth=3;
      context.lineJoin="round";
      context.strokeText(title,x,y+.5);
      context.fillStyle="#e7f0f5";
      context.fillText(title,x,y+.5);
      context.restore();
    }else context.fillText(title, x, y + .5);
    return box;

    function boxesOverlap(other) {
      return other.left - 3 < box.right && other.right + 3 > box.left && other.top - 1 < box.bottom && other.bottom + 1 > box.top;
    }
  }

  destroy() {
    this.field?.stop();
    this.stopTour();
    this.cancellation.abort();
    this.observer.disconnect();
    if (this.frame) cancelAnimationFrame(this.frame);
    this.globe?.destroy();
    this.host.replaceChildren();
  }
}

export async function createAtlasMap(container, options = {}) {
  geographyRequest ??= fetch("/static/v3-earth.json").then(response => {
    if (!response.ok) throw new Error("Offline boundary asset unavailable.");
    return response.json();
  }).then(geography => {
    const layers = Object.fromEntries(Object.entries(geography.layers).map(([scale, rows]) => [scale, rows.map(addRingBounds)]));
    return { ...geography, layers, urban: geography.urban.map(rings => addRingBounds({ rings })) };
  }).catch(() => ({ layers: { "110": [], "50": [], "10": [] }, urban: [] }));
  const [geo,regions]=await Promise.all([geographyRequest,fetch("/static/regions.json").then(r=>r.json()).catch(()=>null)]);
  return new AtlasMap(container, {...geo,regions}, options);
}
