"""Route helpers for the shared global intelligence application."""

from urllib.parse import urlencode

from store import StoreError
from world import REGIONS, World, simulate_event, stable_id
from world_simulations import simulation_catalog

TABS = {"globe", "feed", "entities", "graph", "investigate", "scenario", "decisions"}
BASE_FIELDS = {"tab", "cutoff", "domain", "region", "event", "entity", "source", "direction", "q", "role", "model", "thread"}
POST_FIELDS = {
    "/world/import": set(),
    "/world/propose": {"model", "supersedes", "rationale", "request_id"},
    "/world/review": {"verdict", "proposal", "rationale", "request_id"},
    "/world/outcome": {"metric", "observed", "proposal", "rationale", "request_id"},
}


def model_fields():
    return {"x_" + item["name"] for model in simulation_catalog() for item in model["inputs"]}


def get_world(server):
    if server.world_instance is None:
        with server.world_lock:
            if server.world_instance is None:
                server.world_instance = World(server.store)
    return server.world_instance


def _scenario_inputs(fields, parse_integer):
    return {key[2:]: parse_integer(value) for key, value in fields.items() if key.startswith("x_")}


def dispatch(handler, path, fields, parse_integer):
    from world_ui import render_world
    world = get_world(handler.server)
    tab = fields.get("tab", "globe")
    role = fields.get("role", "analyst")
    if tab not in TABS or role not in ("analyst", "reviewer"):
        raise StoreError(400, "Choose a valid intelligence workspace and demo persona.")
    scope = world.snapshot(fields.get("cutoff") or None, domain=fields.get("domain") or None,
                           region=fields.get("region") or None)
    scope["selected_event_id"] = fields.get("event") or None
    chosen = next((row for row in scope["events"] if row["id"] == scope["selected_event_id"]), None)
    if scope["selected_event_id"] and chosen is None:
        raise StoreError(404, "This event is not visible in the selected domain and cutoff.")
    params = {key: fields[key] for key in BASE_FIELDS if key in fields and key != "thread"}
    params.update(tab=tab, role=role, cutoff=scope["cutoff"], domain=scope["domain"], region=scope["region"])
    models = simulation_catalog()
    scope["models"] = models
    scope["analysis_mode"] = ("deterministic tools with optional local MiniLM ranking"
                              if handler.server.ranker else "deterministic tools and lexical retrieval")

    def run_model(model_id, changes):
        return simulate_event(chosen, model_id, changes)

    simulation = None
    if fields.get("model"):
        simulation = run_model(fields["model"], _scenario_inputs(fields, parse_integer))
    if path == "/api/world":
        return handler.json(scope | {"scenario": simulation, "available_models": models,
                                     "decisions": world.ledger(scope["cutoff"], scope["selected_event_id"])})
    if path == "/api/world/models":
        return handler.json({"format": "atlas.simulation-catalog.v1", "models": models})
    answer, thread = None, None
    if fields.get("q") and tab == "investigate":
        from analyst import open_context, seal_context
        from world_analyst import analyze_world
        current = open_context(fields["thread"], handler.server.thread_key) if fields.get("thread") else None

        def subject_context(snapshot):
            visible = {row["id"] for row in snapshot["entities"]}
            return {name: fields[key] for key, name in (("entity", "selected_entity_id"), ("source", "selected_source_id"))
                    if key in fields and fields[key] in visible}

        scope.update(subject_context(scope))

        def earlier(instant):
            from world import stamp
            if stamp(instant) > scope["cutoff"]:
                raise StoreError(400, "Move the replay cutoff explicitly before opening later information.")
            snapshot = world.snapshot(instant, domain=scope["domain"], region=scope["region"])
            return snapshot | subject_context(snapshot) | {"selected_event_id": scope["selected_event_id"], "models": models}

        answer = analyze_world(scope, fields["q"], ranker=handler.server.ranker, previous=current,
                               at_cutoff=earlier, simulate=run_model if chosen else None)
        state = answer.pop("context_state", None)
        thread = seal_context(state, handler.server.thread_key) if state else None
    if path == "/api/world/analyst":
        return handler.json(answer | {"thread": thread} if answer else None)
    return handler.respond(render_world(scope, params, csrf=handler.server.csrf, models=models,
                                       selected=scope["selected_event_id"], simulation=simulation, answer=answer,
                                       ledger=world.ledger(scope["cutoff"], scope["selected_event_id"]) if tab == "decisions" else (),
                                       thread=thread, notice="World workflow action recorded." if fields.get("saved") == "1" else None),
                           "text/html")


def mutation(handler, path, fields, attachment, parse_integer):
    world = get_world(handler.server)
    cutoff = fields.get("cutoff") or world.default_cutoff
    role = fields.get("role", "analyst")
    rationale = fields.get("rationale", "")
    request_id = fields.get("request_id", "")
    scope = {name: stable_id(fields[name]) for name in ("event", "domain", "region") if fields.get(name)}
    if scope.get("region") and scope["region"] not in REGIONS:
        raise StoreError(400, "Choose an available geographic region.")
    if path == "/world/import":
        if role != "analyst":
            raise StoreError(403, "Use the demonstration analyst persona.")
        world.install(attachment[1])
        next_tab = "feed"
    elif path == "/world/propose":
        world.propose(cutoff, fields.get("event", ""), fields.get("model", ""),
                      _scenario_inputs(fields, parse_integer), role, request_id, rationale,
                      fields.get("supersedes") or None)
        next_tab = "decisions"
    elif path == "/world/review":
        world.review(cutoff, fields.get("proposal", ""), fields.get("verdict", ""), role, request_id, rationale)
        next_tab = "decisions"
    else:
        world.outcomes(cutoff, fields.get("proposal", ""), fields.get("metric", ""),
                       parse_integer(fields.get("observed", "")), role, request_id, rationale)
        next_tab = "decisions"
    query = {"tab": next_tab, "cutoff": cutoff, "role": role, "saved": 1} | scope
    return handler.respond("", "text/plain", 303, location="/world?" + urlencode(query))
