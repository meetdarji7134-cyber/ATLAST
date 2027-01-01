"""ATLAS local-first case server and backwards-compatible simulation API."""

import argparse
from dataclasses import dataclass, replace
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import sqlite3
import sys
from threading import Lock
from urllib.parse import parse_qs, urlencode, urlsplit

# Allow running directly from a source checkout.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from engine import simulate
from evidence import legacy_replay
from finance import INPUT_LIMITS, model_versions, run_lab, simulate_versioned
import inventory
from memo import decision_memo
from ontology import graph_at
from store import CASE_ID, DEFAULT_SITE, MODEL_VERSION, Store, StoreError
from ui import render_workspace
from case_workspace import SCENARIO_FIELDS

HOST = "127.0.0.1"
CHECKPOINTS = (0, 24, 48, 384)
ROLES = {"analyst", "reviewer"}
INPUTS = {"days": 14, "stock": 600, "capacity": 800}
CONTEXT = {*INPUTS, "case", "hours", "site", "role", "model", "mode"}
LAB_FIELDS = {"budget", "seed", "draws", "min_order", "distribution"}
STRESS_FIELDS = {"demand_percent", "duration_delta", "failed_suppliers", "recovery_percent",
                 "recovery_day", "lead_risk", "budget", "seed", "draws", "minimum_lots"}
EXTRA_GET = {
    "/": {"notice"}, "/manufacturing": {"notice"}, "/decisions": {"notice"}, "/data": {"notice"},
    "/memo": {"decision_id"}, "/global": {"radius"}, "/api/geo": {"radius"},
    "/ontology": {"entity", "direction"}, "/lab": LAB_FIELDS, "/api/lab": LAB_FIELDS,
    "/investigate": {"q", "thread"}, "/api/investigate": {"q", "thread"},
    "/cases": {"intel_case", "cutoff", "q", *SCENARIO_FIELDS},
    "/api/cases": {"intel_case", "cutoff", "q", *SCENARIO_FIELDS},
    "/stress": STRESS_FIELDS, "/api/stress": STRESS_FIELDS,
    "/api/sources": set(), "/sources": set(), "/api/correlations": set(),
    "/evaluation": {"cutoff"}, "/api/evaluation": {"cutoff"},
    "/story": {"length", "motion"},
    "/api/case": set(), "/export.json": set(), "/inventory.csv": set(),
}
POST_FIELDS = {
    "/propose": {"request_id", "reason", "supersedes"},
    "/review": {"request_id", "decision_id", "outcome", "reason", "authorization"},
    "/outcome": {"request_id", "decision_id", "resulting_days", "reason"},
    "/case/create": {"request_id", "new_case", "title"},
    "/inventory/preview": {"request_id"},
    "/inventory/upload": {"request_id"},
    "/inventory/confirm": {"request_id", "digest", "preview_token", "staging_token"},
    "/cases/import": {"request_id"},
    "/correlations/review": {"request_id", "candidate", "verdict", "reason"},
}
ROOT = Path(__file__).resolve().parent
BASE_ASSETS = {
    "/atlas.css": ("atlas.css", "text/css"),
    "/finance.css": ("finance.css", "text/css"),
    "/core-v2.css": ("core-v2.css", "text/css"),
    "/world.css": ("world.css", "text/css"),
}
STORY_ASSETS = {"story.js": "text/javascript", "story.css": "text/css"}


@dataclass(frozen=True)
class Context:
    case_id: str
    hours: int
    site: str
    role: str
    inputs: dict[str, int]
    model: str
    mode: str

    @classmethod
    def parse(cls, fields):
        case_id = fields.get("case", CASE_ID)
        hours = integer(fields.get("hours", "0"))
        site = fields.get("site", DEFAULT_SITE)
        role = fields.get("role", "analyst")
        model = fields.get("model", MODEL_VERSION)
        mode = fields.get("mode", "manual")
        if not 0 <= hours <= 8760 or role not in ROLES:
            raise StoreError(400, "Choose a valid exercise checkpoint and demo persona.")
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,63}", model) or mode not in ("manual", "inventory"):
            raise StoreError(400, "Choose an available financial model and input source.")
        for key in (case_id, site):
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", key):
                raise StoreError(400, "Choose a valid case and facility.")
        inputs = {name: integer(fields.get(name, str(default))) for name, default in INPUTS.items()}
        for key, limit in INPUT_LIMITS.items():
            if not 0 <= inputs[key] <= limit:
                raise StoreError(400, f"{key} must be an integer in [0, {limit}].")
        return cls(case_id, hours, site, role, inputs, model, mode)

    def mapping(self):
        return dict(case=self.case_id, hours=self.hours, site=self.site, role=self.role,
                    mode=self.mode, model=self.model, **self.inputs)

    def query(self):
        return urlencode(self.mapping())


def integer(value):
    if not re.fullmatch(r"-?[0-9]{1,9}", value):
        raise StoreError(400, "Scenario inputs must be whole numbers.")
    return int(value)


def form_fields(raw, allowed):
    if len(raw) > 8192:
        raise StoreError(400, "Request fields are too large.")
    try:
        values = parse_qs(raw, strict_parsing=True, keep_blank_values=True, max_num_fields=32,
                          encoding="utf-8", errors="strict")
    except (ValueError, UnicodeError) as exc:
        raise StoreError(400, "Malformed request fields.") from exc
    if any(field not in allowed or len(items) != 1 for field, items in values.items()):
        raise StoreError(400, "Unknown or duplicate request fields.")
    return {field: items[0] for field, items in values.items()}


class CaseServer(ThreadingHTTPServer):
    """One loopback process owns the demo request token and database path."""

    def __init__(self, port, db_path, *, quiet=False, models_dir=None, source_cache=None):
        self.store = Store(db_path)
        state_dir = self.store.path.parent / (self.store.path.stem + "-data")
        self.case_directory = state_dir / "cases"
        self.source_directory = Path(source_cache) if source_cache is not None else state_dir / "sources"
        from traffic import Traffic
        self.traffic = Traffic()
        from news_api import NewsInbox
        self.news = NewsInbox(state_dir / "news")
        self.world_instance = None
        self.world_lock = Lock()
        self.ranker = None
        if models_dir is not None:
            try:
                from semantic_retrieval import OfflineRanker
                self.ranker = OfflineRanker(models_dir, "minilm")
            except Exception as exc:
                print(f"Optional model unavailable ({type(exc).__name__}); using lexical retrieval.",
                      file=sys.stderr)
        self.csrf = secrets.token_urlsafe(32)
        self.preview_key = secrets.token_bytes(32)
        self.thread_key = secrets.token_bytes(32)
        self.quiet = quiet
        super().__init__((HOST, port), Handler)
        self.authority = f"{HOST}:{self.server_port}"
        self.origin = f"http://{self.authority}"

    def inventory_preview_token(self, context, digest):
        scope = (context.case_id, context.site, context.hours, digest)
        return hmac.digest(self.preview_key, json.dumps(scope).encode("ascii"), "sha256").hex()


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, format, *args):
        if not self.server.quiet:
            super().log_message(format, *args)

    def log_request(self, code="-", size="-"):
        self.log_message("%s %s %s", self.command or "-", getattr(self, "path", "").partition("?")[0], code)

    def respond(self, body, content_type, status=200, *, location=None, filename=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; "
                         "script-src 'self'; connect-src 'self'; img-src 'self' data: https://gibs.earthdata.nasa.gov https://www.nps.gov https://server.arcgisonline.com https://basemap.nationalmap.gov https://images.data.gov.sg https://images.data.gov.sg.s3.amazonaws.com https://az511.gov https://www.az511.gov https://az511.com https://www.az511.com; "
                         "font-src 'self'; frame-src https://www.openstreetmap.org; "
                         "form-action 'self'; base-uri 'none'; "
                         "frame-ancestors 'none'")
        if location is not None:
            self.send_header("Location", location)
        if filename is not None:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # Rapid replay changes can cancel the previous browser fetch.
            self.close_connection = True

    def json(self, payload, *, download=False):
        self.respond(json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
                     "application/json", filename="atlas-case.json" if download else None)

    def check_host(self):
        if self.headers.get_all("Host") != [self.server.authority]:
            raise StoreError(403, "Open ATLAS at its loopback address.")

    def case_data(self, context, *, allow_unavailable_model=False):
        from geo import public_evidence

        view = self.server.store.view(context.case_id, context.hours, context.site,
                                      model_inputs=context.inputs, mode=context.mode)
        view["model_options"] = [{"id": item["version"], "label": item["label"]}
                                 for item in model_versions(view["as_of"])]
        has_model = any(option["id"] == context.model for option in view["model_options"])
        plan = (self.compute(context, view, view["inventory_binding"]["inputs"])
                if view["decision_scope"] and (has_model or not allow_unavailable_model) else None)
        view["ontology"] = graph_at(view)
        view["public_disclosures"] = public_evidence(view)
        return view, plan

    @staticmethod
    def compute(context, view, inputs):
        try:
            return simulate_versioned(**inputs, model_version=context.model, cutoff=view["as_of"])
        except ValueError as exc:
            raise StoreError(400, str(exc)) from exc

    def workspace(self, context, *, notice="", error="", status=200, preview=None, path="/"):
        view, plan = self.case_data(context)
        self.respond(render_workspace(view, plan, csrf=self.server.csrf, role=context.role,
                                      inputs=context.inputs, notice=notice, error=error,
                                      import_preview=preview, route=path, controls=context.mapping(),
                                      cases=self.server.store.cases()), "text/html", status)

    def context_for(self, fields):
        context = Context.parse(fields)
        if "site" not in fields and context.case_id != CASE_ID:
            view = self.server.store.view(context.case_id, context.hours)
            return replace(context, site=view["site"]["id"])
        return context

    def do_GET(self):
        try:
            self.check_host()
            path = urlsplit(self.path)
            if (path.path == "/" and not path.query) or path.path == "/workbench":
                from v3_workbench import interface
                return self.respond(interface(self.server.csrf), "text/html")
            if path.path == "/api/news" and not path.query:
                return self.json(self.server.news.reports())
            if path.path in ("/api/locations", "/api/locations/briefing", "/api/locations/analyst"):
                from v3_workbench import locations
                return locations(self, path.path, form_fields(path.query, {"location", "cutoff", "q"}))
            if path.path == "/api/v3/source-health" and not path.query:
                from v3_workbench import source_health as workbench_source_health
                return workbench_source_health(self)
            if path.path in ("/world", "/api/world", "/api/world/models", "/api/world/analyst"):
                from world_http import BASE_FIELDS, dispatch, model_fields
                fields = form_fields(path.query, BASE_FIELDS | model_fields() | {"saved"})
                if path.path == "/api/world/analyst":
                    fields["tab"] = "investigate"
                return dispatch(self, path.path, fields, integer)
            if path.path in BASE_ASSETS and not path.query:
                filename, mime = BASE_ASSETS[path.path]
                return self.respond((ROOT / filename).read_bytes(), mime)
            if path.path.startswith("/static/") and not path.query:
                return self.static(path.path)
            if path.path == "/inventory/sample.csv" and not path.query:
                return self.respond(inventory.UPLOAD_SAMPLE.read_bytes(), "text/csv",
                                    filename="atlas-inventory-sample.csv")
            if path.path == "/api":
                fields = form_fields(path.query, {*INPUTS, "hours"})
                context = Context.parse(fields)
                if context.hours not in CHECKPOINTS:
                    raise StoreError(400, "Choose a valid legacy exercise checkpoint.")
                state = self.server.store.view(CASE_ID, context.hours, DEFAULT_SITE)
                return self.json(dict(plan=simulate(**context.inputs),
                                      replay=legacy_replay(context.hours, state=state)))
            if path.path not in EXTRA_GET:
                raise StoreError(404, "Page not found.")
            fields = form_fields(path.query, CONTEXT | EXTRA_GET[path.path])
            context = self.context_for(fields)
            if path.path in ("/cases", "/api/cases"):
                return self.public_cases(path.path, fields, context)
            if path.path in ("/sources", "/api/sources"):
                return self.source_health(path.path, context)
            if path.path in ("/", "/manufacturing", "/decisions", "/data"):
                notices = {
                    "proposed": "Analyst proposal recorded.",
                    "reviewed": "Reviewer decision recorded.",
                    "imported": "Inventory fixture confirmed.",
                    "already-imported": "This inventory fixture was already confirmed.",
                    "upload-confirmed": "Inventory upload confirmed.",
                    "upload-already-confirmed": "This inventory upload was already confirmed.",
                    "outcome": "Simulated follow-up recorded.",
                    "case-created": "Investigation case created from the Taiwan exercise.",
                }
                return self.workspace(context, path="/" if path.path == "/manufacturing" else path.path,
                                      notice=notices.get(fields.get("notice"), ""))
            view, plan = self.case_data(context)
            if path.path in ("/api/case", "/export.json"):
                return self.json(dict(format="atlas.case.v2", model_version=context.model,
                                      scenario_inputs=view["inventory_binding"]["inputs"] if plan else None,
                                      plan=plan, **view), download=path.path == "/export.json")
            if path.path == "/inventory.csv":
                return self.respond(inventory.spreadsheet(view["inventory"]), "text/csv",
                                    filename="atlas-inventory.csv")
            if path.path == "/memo":
                memo = decision_memo(view, plan, context.model, fields.get("decision_id"))
                return self.respond(memo, "text/plain", filename="atlas-decision-memo.txt")
            self.special_workspace(path.path, fields, context, view, plan)
        except StoreError as error:
            self.respond(str(error) + "\n", "text/plain", error.status)
        except ValueError as error:
            self.respond(str(error) + "\n", "text/plain", 400)
        except sqlite3.Error:
            self.respond("The local database could not complete this request. Retry or check the database.\n",
                         "text/plain", 503)

    def static(self, path):
        from geo_ui import ASSETS
        from v3_workbench import ASSETS as V3_ASSETS
        filename = path.removeprefix("/static/")
        asset_types = ASSETS | STORY_ASSETS | V3_ASSETS
        if filename not in asset_types:
            raise StoreError(404, "Asset not found.")
        target = ROOT / "static" / filename
        if not target.is_file():
            raise StoreError(404, "Asset not found.")
        self.respond(target.read_bytes(), asset_types[filename])

    def public_cases(self, path, fields, context):
        from case_catalog import case_view, catalog
        from case_workspace import public_answer, render_public_case
        cases = catalog(directory=self.server.case_directory)
        if path == "/api/cases" and "intel_case" not in fields:
            return self.json({"format": "atlas.case-catalog.v1", "cases": cases})
        scenario_inputs = {key: integer(fields[key]) for key in SCENARIO_FIELDS if key in fields}
        result = case_view(fields.get("intel_case", "suez-2021"), fields.get("cutoff"),
                           directory=self.server.case_directory, inputs=scenario_inputs)
        question = fields.get("q", "")
        response = public_answer(result, question, ranker=self.server.ranker) if question else None
        if path == "/api/cases":
            return self.json(result | ({"analyst": response} if response else {}))
        return self.respond(render_public_case(result, cases, context.mapping(), csrf=self.server.csrf,
                                               q=question, answer=response), "text/html")

    def source_health(self, path, context):
        from source_cache import source_dashboard
        from workspaces import render_source_monitor
        providers = source_dashboard(self.server.source_directory)
        if path == "/api/sources":
            return self.json({"format": "atlas.source-health.v1", "providers": providers})
        return self.respond(render_source_monitor(context.mapping(), providers), "text/html")

    def special_workspace(self, path, fields, context, view, plan):
        mapping = context.mapping()
        if path == "/story":
            from story_ui import render_story
            return self.respond(render_story(mapping | {key: fields[key] for key in ("length", "motion") if key in fields}),
                                "text/html")
        if path == "/ontology":
            from correlation import view_reviews
            from workspaces import ontology_page
            view["correlations"] = view_reviews(self.server.store, view)
            return self.respond(ontology_page(view, mapping, fields.get("entity"), fields.get("direction", "downstream"),
                                              csrf=self.server.csrf),
                                "text/html")
        if path == "/api/correlations":
            from correlation import view_reviews
            return self.json({"format": "atlas.correlation.v1", "case_id": context.case_id,
                              "site": context.site, "cutoff": view["as_of"],
                              "associations": view_reviews(self.server.store, view)})
        if path in ("/global", "/api/geo"):
            from geo import geography_data
            from geo_ui import render_global
            radius = integer(fields.get("radius", "100"))
            if path == "/api/geo":
                return self.json(geography_data(view, plan, radius))
            return self.respond(render_global(view, plan, mapping, radius_km=radius), "text/html")
        if path in ("/lab", "/api/lab"):
            from finance_ui import render_lab
            from workspaces import page
            if plan is None:
                return self.respond(page("Simulation Lab", mapping, "<p>Choose a modeled facility to run scenarios.</p>",
                                         path="/lab"), "text/html") if path == "/lab" else self.json({"plan": None})
            options = {key: integer(fields.get(key, str(default))) for key, default in
                       (("budget", 500000), ("seed", 2403), ("draws", 1024), ("min_order", 0))}
            options["distribution"] = fields.get("distribution", "recorded")
            binding = view["inventory_binding"]
            result = run_lab(**binding["inputs"], model_version=context.model, cutoff=view["as_of"],
                             supplier_limits=self.supplier_limits(view), **options)
            return self.json(result) if path == "/api/lab" else self.respond(render_lab(result, mapping), "text/html")
        if path in ("/evaluation", "/api/evaluation"):
            from historical import evaluate
            from historical_ui import render_evaluation
            cutoff = fields.get("cutoff", "archive")
            return self.json(evaluate(cutoff)) if path == "/api/evaluation" else self.respond(
                render_evaluation(mapping, cutoff), "text/html")
        if path in ("/stress", "/api/stress"):
            from workspaces import render_stress
            if plan is None:
                raise StoreError(409, "Choose a case with a modeled site.")
            options = self.stress_options(fields)
            result = self.stress(context, view, {"inputs": view["inventory_binding"]["inputs"], **options})
            return self.json(result) if path == "/api/stress" else self.respond(
                render_stress(mapping, options, result), "text/html")
        from analyst import analyze, open_context, seal_context
        from investigation_ui import render_investigation
        question = fields.get("q", "")
        result = None
        thread = None
        if question:
            previous = open_context(fields["thread"], self.server.thread_key) if fields.get("thread") else None
            arguments = self.analyst_arguments(context, view, plan)
            result = analyze(question=question, **arguments, previous=previous, ranker=self.server.ranker,
                             at_hour=lambda hour: self.analyst_at(context, hour), model_version=context.model)
            state = result.pop("context_state", None)
            thread = seal_context(state, self.server.thread_key) if state else None
        return self.json((result | {"thread": thread}) if result else None) if path == "/api/investigate" else self.respond(
            render_investigation(view, mapping, question, result, semantic_ready=self.server.ranker is not None,
                                 thread=thread), "text/html")

    @staticmethod
    def stress_options(fields):
        options = {key: integer(fields[key]) for key in
                   ("demand_percent", "duration_delta", "recovery_percent", "recovery_day", "budget", "seed",
                    "draws", "minimum_lots")
                   if key in fields and fields[key] != ""}
        if fields.get("failed_suppliers"):
            options["failed_suppliers"] = tuple(value.strip() for value in fields["failed_suppliers"].split(","))
        if "lead_risk" in fields:
            if fields["lead_risk"] not in ("0", "1"):
                raise StoreError(400, "Choose a valid lead-time risk setting.")
            options["lead_risk"] = fields["lead_risk"] == "1"
        return options

    @staticmethod
    def supplier_limits(view):
        binding = view.get("inventory_binding", {})
        capacity = binding.get("fields", {}).get("capacity", {})
        if capacity.get("source") == "confirmed_inventory":
            return {row["supplier"]: row["quantity"] for row in capacity["records"]}
        return None

    @staticmethod
    def stress(context, view, changes):
        from stress import run_stress
        options = dict(changes)
        inputs = options.pop("inputs")
        options["supplier_limits"] = Handler.supplier_limits(view)
        return run_stress(**inputs, model_version=context.model, cutoff=view["as_of"], **options)

    def analyst_arguments(self, context, view, plan):
        from geo import geography_data
        disclosures = [item | {"url": item["source_url"], "published_at": item["accepted_at"],
                               "available_at": item["exercise_available_at"], "synthetic": False}
                       for item in view["public_disclosures"]]
        return {
            "view": view, "plan": plan, "inputs": view.get("inventory_binding", {}).get("inputs"),
            "compute": (lambda inputs: self.compute(context, view, inputs)) if plan else None,
            "geography": geography_data(view, plan), "imported": disclosures,
            "stress": (lambda changes: self.stress(context, view, changes)) if plan else None,
            "alternatives": (lambda inputs: run_lab(**inputs, model_version=context.model,
                                                   cutoff=view["as_of"],
                                                   supplier_limits=self.supplier_limits(view))) if plan else None,
        }

    def analyst_at(self, context, hour):
        if type(hour) is not int or not 0 <= hour <= context.hours:
            raise StoreError(400, "The requested cutoff exceeds the active investigation scope.")
        earlier = replace(context, hours=hour)
        view, plan = self.case_data(earlier, allow_unavailable_model=True)
        return self.analyst_arguments(earlier, view, plan)

    def read_mutation(self, path, allowed_fields=None):
        if self.headers.get_all("Origin") != [self.server.origin] or self.headers.get("Sec-Fetch-Site") not in (None, "same-origin"):
            raise StoreError(403, "Open the case workspace locally before submitting changes.")
        lengths = self.headers.get_all("Content-Length")
        if not lengths or len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,9}", lengths[0]):
            raise StoreError(400, "A valid body length is required.")
        length = int(lengths[0])
        upload = path in ("/inventory/upload", "/cases/import", "/world/import")
        if length > (inventory.MAX_REQUEST_BYTES if upload else 8192):
            raise StoreError(413, "Form body is too large.")
        expected_type = "multipart/form-data" if upload else "application/x-www-form-urlencoded"
        if self.headers.get("Transfer-Encoding") is not None or self.headers.get_content_type() != expected_type:
            raise StoreError(415, "Submit changes through an ATLAS form.")
        body = self.rfile.read(length)
        allowed = (CONTEXT | POST_FIELDS[path] if allowed_fields is None else allowed_fields) | {"csrf"}
        attachment = None
        if upload:
            form, filename, content = inventory.upload_parts(self.headers["Content-Type"], body, allowed=allowed,
                                                            suffix=".csv" if path == "/inventory/upload" else ".json")
            attachment = (filename, content)
        else:
            try:
                form = form_fields(body.decode("ascii"), allowed)
            except UnicodeError as exc:
                raise StoreError(400, "The form must use URL encoding.") from exc
        token = form.get("csrf", "").encode("utf-8")
        if not secrets.compare_digest(token, self.server.csrf.encode("ascii")):
            raise StoreError(403, "The form expired. Refresh the case workspace.")
        return form, attachment

    def do_POST(self):
        context = None
        try:
            self.check_host()
            path = urlsplit(self.path)
            if path.path in ("/api/aircraft","/api/cameras") and not path.query:
                from providers5 import request
                fields,_=self.read_mutation(path.path,{"hex","call","area"})
                return self.json(request(path.path,fields))
            if path.path == "/api/intelligence" and not path.query:
                from intelligence import run
                fields, _ = self.read_mutation(path.path, {"question", "links"})
                try:
                    links = json.loads(fields.get("links", "[]"))
                except (ValueError, RecursionError):
                    links = None
                return self.json(run(fields.get("question"), links, self.server.news.reports()["rows"]))
            if path.path == "/api/brief" and not path.query:
                from brief35 import reports
                fields,_=self.read_mutation(path.path, {"code"})
                code=fields.get("code")
                sample=reports(code)
                if sample.get("rows"):
                    self.server.news.include_country(code,sample)
                return self.json(sample)
            if path.path == "/api/traffic" and not path.query:
                fields,_=self.read_mutation(path.path, {"kind","lat","lon"})
                return self.json(self.server.traffic.sample(fields))
            if path.path == "/api/economic/fx" and not path.query:
                self.read_mutation(path.path, set())
                from location_sources import refresh
                result = refresh(self.server.source_directory, "eur-usd", force=True)
                rows = result["records"]
                change = (rows[0]["value"] / rows[1]["value"] - 1) * 100 if len(rows) >= 2 else None
                return self.json(dict(state=result["state"], rates=rows, change_pct=change))
            if path.path == "/api/news/refresh" and not path.query:
                self.read_mutation(path.path, set())
                return self.json(self.server.news.reports(refresh=True))
            if path.path.startswith("/world/") and not path.query:
                from world_http import BASE_FIELDS, POST_FIELDS as WORLD_POST, model_fields, mutation
                if path.path not in WORLD_POST:
                    raise StoreError(404, "World action not found.")
                fields, attachment = self.read_mutation(path.path, BASE_FIELDS | WORLD_POST[path.path] | model_fields())
                return mutation(self, path.path, fields, attachment, integer)
            if path.path not in POST_FIELDS or path.query:
                raise StoreError(404, "Action not found.")
            fields, attachment = self.read_mutation(path.path)
            context = Context.parse(fields)
            notice = self.mutate(path.path, context, fields, attachment)
            if notice:
                destination = context.mapping()
                if path.path == "/cases/import":
                    return self.respond("", "text/plain", 303, location=f"/cases?intel_case={notice}")
                if path.path == "/correlations/review":
                    return self.respond("", "text/plain", 303, location=f"/ontology?{context.query()}")
                if notice == "case-created":
                    destination.update(case=fields["new_case"], hours=0, site=DEFAULT_SITE, model=MODEL_VERSION)
                self.respond("", "text/plain", 303, location=f"/?{urlencode(destination)}&notice={notice}")
        except StoreError as error:
            if context is not None and error.status != 404:
                try:
                    return self.workspace(context, error=str(error), status=error.status)
                except StoreError:
                    pass
            self.respond(str(error) + "\n", "text/plain", error.status)
        except ValueError as error:
            self.respond(str(error) + "\n", "text/plain", 400)
        except sqlite3.Error:
            self.respond("The local database could not record this action. Retry or check the database.\n",
                         "text/plain", 503)

    def mutate(self, path, context, fields, attachment):
        store = self.server.store
        case_id, hours, site = context.case_id, context.hours, context.site
        request_id, reason = fields.get("request_id", ""), fields.get("reason", "")
        if path == "/cases/import":
            from case_catalog import install_case
            if context.role != "analyst":
                raise StoreError(403, "Use the demo analyst persona to install case files.")
            return install_case(attachment[1], self.server.case_directory)
        if path == "/correlations/review":
            from correlation import review
            return review(store, case_id, site, hours, fields.get("candidate", ""), context.role,
                          request_id, fields.get("verdict", ""), reason)
        if path == "/propose":
            store.propose(case_id, hours, site, context.inputs, context.role, request_id,
                          reason, fields.get("supersedes") or None, model_version=context.model, mode=context.mode)
            return "proposed"
        if path == "/case/create":
            store.create_case(fields.get("new_case", ""), fields.get("title", ""), context.role, request_id)
            return "case-created"
        if path == "/outcome":
            store.record_outcome(case_id, hours, site, fields.get("decision_id", ""), context.role,
                                 request_id, integer(fields.get("resulting_days", "")), reason)
            return "outcome"
        if path == "/review":
            decision_id = fields.get("decision_id", "")
            view = store.view(case_id, hours, site)
            if not any(decision["id"] == decision_id for decision in view["decisions"]):
                raise StoreError(404, "This proposal is unavailable in the selected site and checkpoint.")
            outcome = fields.get("outcome", "")
            store.review(case_id, hours, decision_id, context.role, request_id,
                         "accepted" if outcome == "scenario" else outcome, reason,
                         authorization="scenario" if outcome == "scenario" else fields.get("authorization", "operational"))
            return "reviewed"
        if context.role != "analyst":
            raise StoreError(403, "The analyst persona manages inventory imports.")
        if path == "/inventory/upload":
            preview = inventory.stage(store, case_id, site, hours, *attachment)
            self.workspace(context, preview=preview)
            return None
        if path == "/inventory/preview":
            if site != DEFAULT_SITE:
                raise StoreError(400, "This inventory fixture belongs to Fab A.")
            preview = inventory.fixture_preview()
            preview["preview_token"] = self.server.inventory_preview_token(context, preview["digest"])
            self.workspace(context, preview=preview)
            return None
        digest = fields.get("digest", "")
        if fields.get("staging_token"):
            inserted = inventory.confirm_staged(store, case_id, site, hours, fields["staging_token"], digest)
            return "upload-confirmed" if inserted else "upload-already-confirmed"
        expected = self.server.inventory_preview_token(context, digest)
        if not secrets.compare_digest(expected.encode("ascii"), fields.get("preview_token", "").encode("utf-8")):
            raise StoreError(409, "Preview this fixture at the selected checkpoint before confirming it.")
        inserted = inventory.confirm(store, case_id, site, hours, digest)
        return "imported" if inserted else "already-imported"


def main():
    parser = argparse.ArgumentParser(description="Run the offline ATLAS decision workspace.")
    parser.add_argument("--port", type=int, default=8811)
    parser.add_argument("--db", type=Path, default=Path(__file__).parent / ".atlas" / "case.sqlite3")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--models-dir", type=Path, help="Optional path containing a validated local MiniLM model.")
    parser.add_argument("--source-cache", type=Path, help="Optional directory shared with source_cache.py.")
    args = parser.parse_args()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    with CaseServer(args.port, args.db, quiet=args.quiet, models_dir=args.models_dir,
                    source_cache=args.source_cache) as server:
        print(f"Open {server.origin}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
