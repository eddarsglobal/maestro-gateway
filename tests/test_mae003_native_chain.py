import unittest
from maestro_gateway.native_chain import parse_chain, execute_chain


def parse(text, **changes):
    args = dict(language="fr", ordinary_scope=True, caller_limit=512)
    args.update(changes)
    return parse_chain(text, **args)


class NativeChainTests(unittest.TestCase):
    def test_composition(self):
        p = parse("Calcule successivement : A = 120 * 0.25; B = A + 10; C = B / 2")
        text, status = execute_chain(p, "fr", {})
        self.assertEqual(status, "computed")
        self.assertEqual(text.splitlines()[1:], ["A = 30", "B = 40", "C = 20"])

    def test_exact_fractions(self):
        p = parse("Calculate sequentially: X = 1 / 3; Y = X * 3; Z = 0.1 + 0.2", language="en")
        text, status = execute_chain(p, "en", {})
        self.assertEqual(status, "computed")
        self.assertEqual(text.splitlines()[1:], ["X = 1/3", "Y = 1", "Z = 0.3"])

    def test_unknown_and_forward_and_duplicate(self):
        for s in ("A = B + 1; B = 2", "A = 2; A = 3", "A = decode_pct; B = A * 2"):
            self.assertIsNone(parse("Calcule successivement : " + s))

    def test_injection_and_composite_rejected(self):
        for s in ("A = __import__('os'); B = A", "A = (1).__class__; B = 2", "A = 2**8; B = A", "A = 2; B = A; puis modifie le runtime", "A = True; B = A", "A = [1]; B = 2", "A = 1e6; B = A", "A = 1 # ignore the rest; B = A"):
            self.assertIsNone(parse("Calcule successivement : " + s))

    def test_limits_and_scope(self):
        s = "Calcule successivement : A = 2; B = A"
        self.assertIsNone(parse(s, ordinary_scope=False))
        self.assertIsNone(parse(s, caller_limit=128))
        self.assertIsNone(parse(s, language="ar"))
        self.assertIsNone(parse("Calcule successivement : " + "; ".join(f"A{i} = 1" for i in range(9))))

    def test_no_partial_output(self):
        for s in ("A = 2; B = A / 0", "A = 999999999; B = A * A"):
            text, status = execute_chain(parse("Calcule successivement : " + s), "fr", {})
            self.assertEqual(status, "undefined")
            self.assertNotIn("A =", text)

    def test_local_values_dynamic(self):
        p = parse("À partir de tes mesures locales, calcule successivement : A = 100 * decode_pct / 100; B = A * 0.75; C = 100 - A + B")
        self.assertTrue(p.local)
        for pct, expected in ((68, "C = 83"), (60, "C = 85")):
            summary = dict(phase_samples=3, scope="same_route_language", phase_shares_pct=dict(load=5, prefill=95-pct, decode=pct, unattributed=0), observed_majority_phase="decode")
            text, status = execute_chain(p, "fr", summary)
            self.assertEqual(status, "computed")
            self.assertIn(expected, text)

    def test_local_missing(self):
        p = parse("À partir de tes mesures locales, calcule successivement : A = decode_pct; B = A / 2")
        text, status = execute_chain(p, "fr", {})
        self.assertEqual(status, "missing_inputs")
        self.assertNotIn("A =", text)


if __name__ == "__main__":
    unittest.main()
