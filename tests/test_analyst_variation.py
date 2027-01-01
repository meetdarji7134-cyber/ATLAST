"""Arithmetic and ambiguity checks outside the frozen evaluation corpus."""
import random
from unittest import TestCase
from tests import test_scenario_interpretation as base


class AnalystVariation(TestCase):
    setUp = base.ScenarioInterpretation.setUp
    ask = base.ScenarioInterpretation.ask

    def test_no_spending(self):
        rng = random.Random(478)
        for _ in range(30):
            n, beds = rng.randint(2,500), rng.randint(2,500)
            with self.subTest(people=n, beds=beds):
                run = self.ask(f"Simulate shelter allocation with {n} people, {beds} existing beds and budget $0.")
                result = run["calculation"]["result"]
                winner = next(o for o in result["options"] if o["id"] == result["recommendation"])
                self.assertEqual(winner["metrics"]["unmet_people"],max(n-beds,0))
                self.assertEqual(winner["metrics"]["incremental_cost"],0)

    def test_inconsistent_constraints(self):
        answer = self.ask("Simulate shelter allocation with budget $100 and budget $500.")
        self.assertEqual(answer["interpretation"]["status"],"clarification-required")
        self.assertFalse(answer.get("calculation"))
