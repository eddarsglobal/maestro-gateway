"""Regression for competing arithmetic and self-knowledge admission."""
import unittest
from maestro_gateway.hybrid_calculation import select_planning_intent
from maestro_gateway.native_performance import operational_self_requested
from maestro_gateway.semantic_plan import evaluate_semantic_plan

LIBRARY = "Une bibliothèque reçoit 24 cartons contenant chacun 35 livres. Elle donne 120 livres à une école, puis répartit équitablement les livres restants entre 8 salles. Chaque salle reçoit ensuite 15 livres supplémentaires. Combien de livres possède finalement chaque salle ? Explique ton raisonnement."


class PlanningPriorityTests(unittest.TestCase):
    def route(self, prompt, language="fr", **changes):
        args = dict(caller_limit=512, arithmetic_scope=True,
                    self_knowledge_candidate=operational_self_requested(prompt))
        args.update(changes)
        return select_planning_intent(prompt, language, **args)

    def test_exact_collision(self):
        self.assertTrue(operational_self_requested(LIBRARY))
        problem, self_active = self.route(LIBRARY)
        self.assertIsNotNone(problem)
        self.assertFalse(self_active)
        self.assertEqual(tuple(v for _, v in problem.quantities), (24,35,120,8,15))

    def test_english_collision(self):
        prompt = "A library has 48 shelves with 17 books each. It gives away 36 books. How many books remain? Explain your reasoning."
        self.assertTrue(operational_self_requested(prompt))
        problem, self_active = self.route(prompt, "en")
        self.assertIsNotNone(problem)
        self.assertFalse(self_active)

    def test_real_self_knowledge_preserved(self):
        for prompt in ("Analyse tes performances et ta vitesse d'inférence.", "How can you improve your reasoning speed?"):
            language = "en" if prompt.startswith("How") else "fr"
            self.assertTrue(operational_self_requested(prompt))
            self.assertEqual(self.route(prompt, language), (None, True))

    def test_scope_and_budget_preserved(self):
        for changes in (dict(arithmetic_scope=False), dict(caller_limit=128)):
            self.assertEqual(self.route(LIBRARY, **changes), (None, True))
        self.assertEqual(self.route(LIBRARY, arithmetic_scope=False, self_knowledge_candidate=False), (None, False))

    def test_no_new_admission_of_composite_requests(self):
        for prompt in (LIBRARY + " Traduis ensuite en arabe.", LIBRARY + " Donne aussi 3 exemples."):
            self.assertIsNone(self.route(prompt)[0])
        self.assertEqual(self.route("Bonjour."), (None, False))

    def test_existing_compiler_reuse_with_admitted_problem(self):
        problem, self_active = self.route(LIBRARY)
        self.assertFalse(self_active)
        out, status, steps = evaluate_semantic_plan(problem, "(A*B-C)/D+E", done=True, reason="stop", early=False)
        self.assertEqual((status, steps), ("computed", 4))
        self.assertIn("Résultat de ce plan : 105.", out)


    def test_library_existing_mission_gates_and_delivery_guard(self):
        # Exercise the actual project gate functions, not only a Boolean
        # fixture. No Core instance, provider, registry, model or user files.
        from maestro_gateway import mission as m
        from maestro_gateway.native_phase_report import phase_report_requested
        from maestro_gateway.native_chain import parse_chain
        from maestro_gateway.conversation_fact_contract import build_fact_contract
        prompt = LIBRARY
        language = m.resolve_conversation_language(
            prompt, [], "fr", language_hint=m.response_language_hint,
            detect_explicit_language=m.explicit_requested_language)
        self.assertEqual(language, "fr")
        task, _, _, _, core_candidate = m._deterministic_core_preflight(
            prompt, workspace_active=False, ui_language=language, model=None)
        self.assertIsNone(core_candidate)
        self.assertIsNone(m._conversation_domain(prompt))
        self.assertFalse(m.asks_about_language_capabilities(prompt, None))
        self.assertFalse(m.asks_about_capabilities(prompt))
        self.assertFalse(m.asks_about_permissions(prompt))
        self.assertFalse(m.asks_about_previous_language(prompt))
        self.assertFalse(m.reference_context_requested(prompt))
        self.assertFalse(m.linguistic_revision_requested(prompt, language))
        self.assertFalse(m._maestro_identity_intent(prompt, language))
        self.assertIsNone(phase_report_requested(prompt, language, ordinary_scope=True, caller_limit=512))
        self.assertIsNone(parse_chain(prompt, language, ordinary_scope=True, caller_limit=512))
        self.assertFalse(m.direct_fast_lane_eligible(prompt, task, workspace_active=False))
        self.assertIsNone(m.fact_grounded_identity_instruction(prompt, language))
        self.assertFalse(m.structured_identity_slot_count(prompt, language))
        limit = m.reconcile_bounded_structure_budget(
            task, prompt, m.bounded_response_tokens(task, prompt, 512), 512)
        self.assertGreaterEqual(limit, 192)
        policy = m.stream_completion_policy(task, prompt, workspace_active=False,
                                            max_tokens=limit, direct_fast_lane=False)
        self.assertEqual(policy.get("mode"), "disabled")
        problem, self_active = self.route(prompt, caller_limit=limit)
        self.assertIsNotNone(problem)
        self.assertFalse(self_active)
        out, status, steps = evaluate_semantic_plan(problem, "(A*B-C)/D+E",
                                                    done=True, reason="stop", early=False)
        self.assertEqual((status, steps), ("computed", 4))
        quality = m.evaluate_response(prompt, out, completion_reason=None,
                                      fact_contract=build_fact_contract([], prompt))
        self.assertTrue(quality.accepted, quality.reason)



if __name__ == "__main__":
    unittest.main()
