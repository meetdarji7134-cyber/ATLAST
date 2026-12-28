import json
import random
import unittest

if __package__:
    from .engine import simulate
else:
    from engine import simulate


class PlannerTests(unittest.TestCase):
    def test_default_economics(self):
        plan = simulate()
        self.assertEqual(plan["order"], 800)
        self.assertEqual(plan["baseline"], 160000)
        self.assertEqual(plan["cost"], 97000)
        self.assertEqual(plan["savings"], 63000)
        self.assertEqual([c["cost"] for c in plan["scenarios"]], [82000, 82000, 142000])
        self.assertEqual(json.loads(json.dumps(plan, allow_nan=False)), plan)

    def test_fee_tie(self):
        self.assertEqual(simulate(capacity=200)["break_even"], 200)
        self.assertEqual(simulate(capacity=200)["order"], 0)
        self.assertEqual(simulate(capacity=201)["savings"], 130)

    def test_edges(self):
        self.assertEqual(simulate(capacity=0)["savings"], 0)
        self.assertEqual(simulate(90, 100000, 100000)["cost"], 0)
        self.assertEqual(simulate(0, 0, 0)["baseline"], 15000)
        self.assertEqual(simulate(14, 600, 2000)["order"], 800)

    def test_invalid(self):
        for field, upper in [("days", 90), ("stock", 100000), ("capacity", 100000)]:
            for bad in [True, -1, upper + 1, "4", 3.5, float("nan"), None]:
                with self.subTest(field=field, bad=bad), self.assertRaises(ValueError):
                    simulate(**{field: bad})

    def test_against_exhaustive_search(self):
        rng = random.Random(113)
        for _ in range(100):
            d, s, cap = rng.randrange(30), rng.randrange(2001), rng.randrange(1501)
            plan = simulate(d, s, cap)
            def brute(q):
                missing = sum(max(0, n * 100 - s - q) for n in (d-3, d, d, d+3))
                return missing * 50 + q * 70 + 26000 * bool(q)
            self.assertEqual((plan["cost"], plan["order"]),
                             min((brute(q), q) for q in range(cap + 1)))


if __name__ == "__main__":
    unittest.main()
