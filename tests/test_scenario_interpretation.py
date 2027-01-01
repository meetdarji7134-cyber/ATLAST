"""Independent-input checks through the public World Analyst contract."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from store import Store
from world import World
from world_analyst import analyze_world
from world_simulations import simulate, simulation_catalog


class ScenarioInterpretation(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        world = World(Store(Path(directory.name) / "interpretation.sqlite3"))
        self.scope = world.snapshot() | {"models": simulation_catalog()}

    def ask(self, question, model="shelter-allocation", **options):
        selection = self.scope | {"selected_event_id": "exercise-" + model}
        return analyze_world(selection, question, simulate=simulate, **options)

    def test_explicit_zero_budget_never_becomes_default(self):
        answer = self.ask("Simulate emergency shelter allocation. If 90 people need shelter, 35 beds already exist "
                          "and the incremental budget is zero, report the unresolved requirement.")
        result = answer["calculation"]["result"]
        actual = {name: result["inputs"][name] for name in ("budget", "people", "existing_beds")}
        self.assertEqual({"budget": 0, "people": 90, "existing_beds": 35}, actual)
        choice = next(row for row in result["options"] if row["id"] == result["recommendation"])
        self.assertEqual(55, choice["metrics"]["unmet_people"])

    def test_selected_event_can_infer_scenario_without_a_command_prefix(self):
        answer = self.ask("If 90 people need shelter, 35 beds already exist and the incremental budget is zero, "
                          "report the unresolved requirement.")
        interpretation = answer["calculation"]["interpretation"]
        fields = {row["name"]: row for row in interpretation["fields"]}
        self.assertEqual((0, "explicit"), (fields["budget"]["value"], fields["budget"]["origin"]))
        self.assertEqual("exercise-default", fields["reserve_beds"]["origin"])
        self.assertTrue(interpretation["requires_confirmation"])

    def test_relative_percentage_uses_and_labels_prior_values(self):
        model = "manufacturing-inventory"
        first = self.ask("Simulate with capacity to 280 and stock to 614.", model)
        second = self.ask("What changes if available capacity decreases by 30 percent?", model,
                          previous=first["context_state"])
        fields = {row["name"]: row for row in second["calculation"]["interpretation"]["fields"]}
        self.assertEqual((196, "derived"), (fields["capacity"]["value"], fields["capacity"]["origin"]))
        self.assertEqual((614, "prior"), (fields["stock"]["value"], fields["stock"]["origin"]))
        separate = self.ask("What changes if available capacity decreases by 30 percent?", model)
        self.assertNotEqual(196, separate["calculation"]["result"]["inputs"]["capacity"])

    def test_exact_unit_and_written_number_conversions(self):
        answer = self.ask("Simulate with a 0.092 MW load, grid supply 41000 W and 120 minutes.",
                          "energy-storage-coverage")
        self.assertEqual({"demand": 92, "grid_supply": 41, "hours": 2}, answer["calculation"]["changes"])
        budget = self.ask("Simulate with one hundred and twenty-three people and the budget is USD 2.345,00.")
        self.assertEqual({"people": 123, "budget": 2345}, budget["calculation"]["changes"])

    def test_invalid_currency_fraction_and_conflict_require_clarification(self):
        for question in ("What if the budget is €150?", "What if budget is 1.50 USD?", "What if budget is zero or 500?",
                         "What if budget is negative ten?", "What if people are three hundred and five, or one?",
                         "What if a specialist is 10% more certain?", "Simulate with budget TBD and 60 people."):
            with self.subTest(question=question):
                answer = self.ask(question)
                self.assertEqual("abstained", answer["status"])
                self.assertEqual("clarification-required", answer["interpretation"]["status"])

    def test_coordinated_zeroes_keep_both_absent_inputs(self):
        answer = self.ask("Simulate four hours of 10 kW demand with no grid power or usable battery. "
                          "Charging connection offers 10 kW.", "energy-storage-coverage")
        fields = {row["name"]: row for row in answer["calculation"]["interpretation"]["fields"]}
        for name in ("grid_supply", "initial_charge"):
            self.assertEqual((0, "explicit"), (fields[name]["value"], fields[name]["origin"]))
