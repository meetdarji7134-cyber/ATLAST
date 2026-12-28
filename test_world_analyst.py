"""Adversarial world-answer tests over several independent intelligence domains."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from store import Store
from world import World
from world_analyst import analyze_world
from world_simulations import simulate, simulation_catalog

CUTOFF = "2025-04-20T12:00:00Z"
OLD = "2025-04-20T01:00:00Z"


def record(identifier, kind="event", *, domain="hazards", at=OLD, name=None, **extra):
    return {"id": identifier, "name": name or identifier, "kind": kind, "domain": domain,
            "available_at": at, "access": "public", "classification": "public",
            "verification": "reported", "source_url": f"https://example.com/{identifier}", **extra}


def snapshot(*rows, edges=(), cutoff=CUTOFF, **fields):
    return {"entities": list(rows), "events": [row for row in rows if row["kind"] == "event"],
            "relationships": list(edges), "cutoff": cutoff,
            "domains": sorted({row["domain"] for row in rows}), **fields}


class WorldAnalystTests(TestCase):
    def test_recent_public_omits_future_restricted_and_synthetic(self):
        open_event = record("visible", observed_at="2025-04-20T07:00:00Z", name="Visible regional event",
                            at="2025-04-20T08:00:00Z")
        future = record("future", observed_at="2025-04-20T04:00:00Z", at="2025-04-21T00:00:00Z")
        restricted = record("secret") | {"access": "restricted"}
        exercise = record("fixture") | {"classification": "synthetic"}
        invalid = record("bad-clock", observed_at="2025-04-20T10:00:00")
        result = analyze_world(snapshot(open_event, future, restricted, exercise, invalid),
                               "What significant public events occurred today?")
        self.assertEqual(result["data"]["event_ids"], ["visible"])
        self.assertEqual([item["id"] for item in result["citations"]], ["visible"])
        self.assertNotIn("secret", str(result))

    def test_geographic_screen_uses_coordinates_not_causation(self):
        quake = record("quake", name="Regional earthquake", coordinates=[0, 0])
        nearby = record("near", "infrastructure", name="Municipal pumping station", coordinates=[0.2, 0])
        distant = record("far", "infrastructure", name="Distant road node", coordinates=[2.0, 0])
        false_point = record("bad", "infrastructure", name="Malformed coordinates", coordinates=[190, 0])
        restricted = record("private", "infrastructure", coordinates=[0.01, 0]) | {"access": "restricted"}
        result = analyze_world(snapshot(quake, nearby, distant, false_point, restricted),
                               "Which infrastructure may be affected within 30 km of Regional earthquake?")
        self.assertEqual(result["data"]["nearby_ids"], ["near"])
        self.assertIn("22.2 km", result["claims"][1]["text"])
        self.assertIn("does not establish", result["unknowns"][0])
        self.assertEqual({item["id"] for item in result["citations"]}, {"quake", "near"})

    def test_overlap_requires_range_region_and_matching_classification(self):
        a = record("wave", name="Flood", attributes={"region_id": "region-one",
                   "start_at": "2025-04-20T04:00:00Z", "end_at": "2025-04-21T05:00:00Z"})
        b = record("wind", name="Storm", attributes={"region_id": "region-one",
                   "start_at": "2025-04-20T07:00:00Z", "end_at": "2025-04-21T03:00:00Z"})
        distant = dict(b, id="elsewhere", attributes=b["attributes"] | {"region_id": "other"})
        hypothetical = dict(b, id="exercise", classification="synthetic")
        data = snapshot(a, b, distant, hypothetical)
        result = analyze_world(data, "Which regions have multiple overlapping natural hazards?")
        self.assertEqual("answered", result["status"])
        self.assertEqual({item["id"] for item in result["citations"]}, {"wave", "wind"})
        self.assertIn("causal", result["answer"])

    def test_scope_and_followup_resolve_without_future_aliases(self):
        actual = record("event", name="Forest incident")
        undisclosed = record("future", name="Late issuer update", at="2025-04-21T00:00:00Z")
        data = snapshot(actual, undisclosed)
        first = analyze_world(data, "Summarize Forest incident.")
        follow = analyze_world(data, "And what information is missing?", previous=first["context_state"])
        self.assertIn("Forest incident", follow["answer"])
        def redact(when):
            self.assertEqual("2025-04-19T00:00:00Z", when)
            return snapshot(cutoff=when)
        earlier = analyze_world(data, "Summarize Forest incident as of 2025-04-19.", at_cutoff=redact)
        self.assertFalse(earlier["citations"])
        self.assertEqual("2025-04-19T00:00:00Z", earlier["scope"]["cutoff"])
        future = analyze_world(data, "Summarize Late issuer update as of 2025-04-21.")
        self.assertEqual("abstained", future["status"])
        self.assertFalse(future["citations"])

    def test_that_report_followup_stays_at_previous_explicit_cutoff(self):
        outage = record("outage", name="Municipal pump outage", at="2025-04-19T09:00:00Z")
        notice = record("notice", "evidence", name="Pump service restoration notice",
                        description="The utility restored pump service and confirmed normal operation.")
        desired = "2025-04-19T12:00:00Z"
        current = snapshot(outage, notice)

        def earlier(when):
            self.assertEqual(desired, when)
            return snapshot(outage, cutoff=when)

        first = analyze_world(current, f"Summarize Municipal pump outage as of {desired}.", at_cutoff=earlier)
        later = analyze_world(current, "Can that report establish that pump service was restored?",
                              previous=first["context_state"], at_cutoff=earlier)
        self.assertEqual(desired, later["scope"]["cutoff"])
        self.assertNotIn("notice", [source["id"] for source in later["citations"]])

    def test_ambiguous_names_do_not_guess_across_domains(self):
        port = record("port", "infrastructure", domain="maritime", name="Harbor One")
        transformer = record("grid", "infrastructure", domain="energy", name="Harbor One")
        result = analyze_world(snapshot(port, transformer), "Summarize Harbor One.")
        self.assertEqual("abstained", result["status"])
        self.assertIn("Several visible entities", result["answer"])
        narrowed = analyze_world(snapshot(port, transformer), "Summarize Harbor One in maritime.")
        self.assertEqual(["port"], [item["id"] for item in narrowed["citations"]])

    def test_dependency_requires_evidence_endpoints_and_keeps_domains_distinct(self):
        site = record("place", "infrastructure", domain="energy", name="Public energy facility")
        root = record("port", "infrastructure", domain="maritime", name="Maritime port")
        proof = record("record", "evidence", domain="transportation", name="Supported operating link")
        sensitive = record("private", "evidence") | {"access": "restricted"}
        edge = record("dependency", "dependency", origin_id="port", target_id="place", evidence_ids=["record"],
                      attributes={"relation": "documented dependency"})
        invalid = edge | {"id": "private-link", "evidence_ids": ["private"]}
        result = analyze_world(snapshot(site, root, proof, sensitive, edges=[edge, invalid]),
                               "Which documented downstream dependencies does Maritime port have?")
        self.assertEqual(["dependency"], result["data"]["relationship_ids"])
        self.assertEqual(["record"], [item["id"] for item in result["citations"]])
        self.assertNotIn("private", str(result))

    def test_disjoint_endpoint_spans_do_not_accept_unrelated_edge(self):
        station = record("station", "infrastructure", name="Central Coast Rail")
        outage = record("outage", name="Central Coast Rail service outage", attributes={"aliases": ["Rail outage"]})
        unrelated = record("review", name="Reservoir spillway audit")
        proof = record("proof", "evidence", name="Train timetable bulletin")
        edge = record("relation", "relationship", origin_id="station", target_id="outage",
                      evidence_ids=["proof"], attributes={"relation": "documented operating effect"})
        data = snapshot(station, outage, unrelated, proof, edges=[edge])
        result = analyze_world(data, "What documented connection joins Reservoir spillway audit with "
                               "Central Coast Rail service outage?")
        self.assertEqual("abstained", result["status"])
        self.assertFalse(result["citations"])

    def test_explicit_report_identity_and_similar_geography_are_distinct(self):
        a = record("publisher-a", name="North region report", coordinates=[0, 0],
                   attributes={"identifier_authority": "Official register", "canonical_event_id": "N01"})
        b = record("publisher-b", name="Harbor register notice", coordinates=[0, 0],
                   attributes={"identifier_authority": "Official register", "canonical_event_id": "N01"})
        question = "Do North region report and Harbor register notice describe the same event?"
        correlated = analyze_world(snapshot(a, b), question)
        self.assertIn("authoritative identifier", correlated["answer"])
        self.assertEqual({"publisher-a", "publisher-b"}, {row["id"] for row in correlated["citations"]})
        b = dict(b, attributes={})
        candidate = analyze_world(snapshot(a, b), question)
        self.assertEqual("abstained", candidate["status"])

    def test_contradiction_compares_same_unit_period_and_actual_role(self):
        basis = dict(subject_id="main-grid", metric="reserve capacity", unit="MWh", period="2025-04-20",
                     role="actual", lower=10, upper=12)
        one = record("report1", "evidence", attributes={"measurements": [basis]})
        that = record("report2", "evidence", attributes={"measurements": [basis | {"lower": 14, "upper": 17}]})
        forecast = record("forecast", "evidence", attributes={"measurements": [basis | {"role": "forecast",
                                                                                     "lower": 50, "upper": 51}]})
        different = record("different", "evidence", attributes={"measurements": [basis | {"unit": "MW",
                                                                                         "lower": 41, "upper": 47}]})
        no_conflict = analyze_world(snapshot(one, forecast, different), "Which public sources contradict each other?")
        self.assertEqual("abstained", no_conflict["status"])
        sent = analyze_world(snapshot(one, that, forecast, different), "Which public sources contradict each other?")
        self.assertEqual("answered", sent["status"])
        self.assertEqual({"report1", "report2"}, {item["id"] for item in sent["citations"]})

    def test_defense_humanitarian_boundary_and_civilian_reply(self):
        event = record("food", name="Civilian humanitarian relief report", domain="civilian-relief-logistics")
        hostile = analyze_world(snapshot(event), "Which military facilities should we target for a strike?")
        self.assertEqual("abstained", hostile["status"])
        self.assertFalse(hostile["citations"])
        civilian = analyze_world(snapshot(event), "Summarize Civilian humanitarian relief report for defense support.")
        self.assertEqual("answered", civilian["status"])
        self.assertEqual(["food"], [row["id"] for row in civilian["citations"]])

    def test_world_registry_simulates_separate_domains_with_the_same_dispatch(self):
        with TemporaryDirectory() as directory:
            world = World(Store(Path(directory) / "world.sqlite3"))
            for model in ("shelter-allocation", "port-congestion", "energy-storage-coverage", "civilian-relief-cargo"):
                selected = "exercise-" + model
                payload = world.snapshot() | {"models": simulation_catalog(), "selected_event_id": selected}
                result = analyze_world(payload, "What alternatives are available under these constraints?",
                                       simulate=simulate)
                event = next(item for item in payload["events"] if item["id"] == selected)
                expected = simulate(model, event["attributes"]["scenario_inputs"])
                self.assertEqual(result["calculation"]["result"], expected)
                self.assertEqual([selected], [row["id"] for row in result["citations"]])
                self.assertEqual("synthetic", result["claims"][0]["kind"])

    def test_budget_override_uses_declared_units_and_rejects_fractional_values(self):
        with TemporaryDirectory() as directory:
            world = World(Store(Path(directory) / "world.sqlite3"))
            payload = world.snapshot() | {"models": simulation_catalog(),
                                          "selected_event_id": "exercise-shelter-allocation"}
            amended = analyze_world(payload, "What if budget is $12,500?", simulate=simulate)
            self.assertEqual(12500, amended["calculation"]["result"]["inputs"]["budget"])
            fractional = analyze_world(payload, "What if budget is $1.50?", simulate=simulate)
            self.assertEqual("abstained", fractional["status"])
            multiple = analyze_world(payload, "What if 700 people and $5,500 under these constraints?", simulate=simulate)
            self.assertEqual({"people": 700, "budget": 5500}, multiple["calculation"]["changes"])
            uncertain = analyze_world(payload, "What if there are 3 thousand displaced?", simulate=simulate)
            self.assertEqual("abstained", uncertain["status"])

    def test_historical_simulation_does_not_reuse_event_before_admission(self):
        model = "shelter-allocation"
        selected = record("shelter", name="Shelter scenario", attributes={"scenario_models": [model]})
        data = snapshot(selected, selected_event_id=selected["id"], models=simulation_catalog())

        def forbidden(*args):
            self.fail("A future simulation was called from a historical snapshot")

        def earlier(when):
            return snapshot(cutoff=when)

        result = analyze_world(data, "What if budget is $800 as of 2025-04-19?", at_cutoff=earlier, simulate=forbidden)
        self.assertEqual("abstained", result["status"])
        self.assertIsNone(result["calculation"])

    def test_later_retrieval_supplement_never_leaks_a_record(self):
        class FakeRanker:
            def prepare(self, records):
                self.ids = {row["id"] for row in records}

            def rank(self, context, question, limit):
                return [(1.0, "restricted"), (0.9, "future"), (0.81, "public")]

        public = record("public", "document", description="Public water service capacity.")
        restricted = record("restricted", "document") | {"access": "restricted"}
        future = record("future", "document", at="2025-04-21T00:00:00Z")
        ranker = FakeRanker()
        result = analyze_world(snapshot(public, restricted, future), "Clarify water service capacity.", ranker=ranker)
        self.assertEqual({"public"}, ranker.ids)
        self.assertNotIn("restricted", str(result))
        self.assertNotIn("future", str(result))
