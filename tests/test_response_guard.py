import unittest

from maestro_gateway.delivery_contracts import (
    identity_turn_requested, observed_regression_failure,
)

from maestro_gateway.semantic_verifier import verify_queue_state_response, grounded_queue_retry_note

from maestro_gateway.response_guard import (
    evaluate_response, asks_about_language_capabilities,
)


class ResponseGuardTests(unittest.TestCase):
    def test_exact_echo_rejected(self):
        prompt = (
            "Peux-tu ouvrir mes fichiers "
            "et les corriger directement ?"
        )

        result = evaluate_response(
            prompt,
            prompt,
        )

        self.assertFalse(
            result.accepted
        )
        self.assertEqual(
            result.reason,
            "exact_prompt_echo",
        )

    def test_substantive_answer_accepted(self):
        result = evaluate_response(
            "Peux-tu ouvrir mes fichiers ?",
            (
                "Oui, après autorisation d'un "
                "workspace local je peux lire "
                "les fichiers autorisés."
            ),
        )

        self.assertTrue(
            result.accepted
        )

    def test_explicit_repeat_allowed(self):
        prompt = (
            "Répète exactement : bonjour MAESTRO"
        )

        result = evaluate_response(
            prompt,
            prompt,
        )

        self.assertTrue(
            result.accepted
        )



    def test_followup_numeric_delta_not_false_stale(self):
        previous = "Les compteurs sont : DONE 5, FAILED 3, LEASED 2, QUEUED 2."
        current = (
            "Les compteurs sont : DONE 6, FAILED 3, LEASED 1, "
            "QUEUED 2. Référence GALAXIE-47."
        )
        result = evaluate_response(
            "Maintenant une tâche LEASED passe à DONE. Rappelle GALAXIE-47.",
            current,
            prior_output=previous,
            prior_user_prompt="Donne les quatre compteurs de la file de travail.",
        )
        self.assertTrue(result.accepted, result.reason)

    def test_stale_same_output_still_rejected(self):
        previous = "Les compteurs sont : DONE 5, FAILED 3, LEASED 2, QUEUED 2."
        result = evaluate_response(
            "Maintenant une tâche LEASED passe à DONE.",
            previous,
            prior_output=previous,
            prior_user_prompt="Donne les quatre compteurs.",
        )
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "stale_previous_answer")

    def test_stale_decorative_variant_still_rejected(self):
        previous = "Les compteurs sont : DONE 5, FAILED 3, LEASED 2, QUEUED 2."
        result = evaluate_response(
            "Maintenant une tâche LEASED passe à DONE.",
            previous + " D'accord.",
            prior_output=previous,
            prior_user_prompt="Donne les quatre compteurs.",
        )
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "stale_previous_answer")



class QueueStateLiveP002Tests(unittest.TestCase):
    first = (
        "Une file de travail contient 12 tâches. Cinq sont terminées (DONE), "
        "trois ont échoué (FAILED) et deux sont en cours (LEASED). "
        "Combien restent en attente (QUEUED) ? Explique brièvement ton calcul. "
        "Notre référence est GALAXIE-47."
    )
    follow = (
        "Maintenant, une des tâches LEASED passe à DONE. Rien d'autre ne change. "
        "Donne les quatre nouveaux compteurs et rappelle la référence de test."
    )
    history = [{"role": "user", "content": first},
               {"role": "assistant", "content": "QUEUED 99"}]

    def test_initial_correct(self):
        result = verify_queue_state_response(self.first, "Il reste 2 tâches en file d'attente.")
        self.assertIsNotNone(result)
        self.assertTrue(result.accepted)

    def test_initial_wrong_rejected(self):
        result = verify_queue_state_response(self.first, "Il reste 0 tâches en file d'attente.")
        self.assertIsNotNone(result)
        self.assertFalse(result.accepted)

    def test_initial_contradiction_rejected(self):
        result = verify_queue_state_response(self.first, "12 tâches sont en queue. Il reste 2 tâches en queue.")
        self.assertIsNotNone(result)
        self.assertFalse(result.accepted)

    def test_followup_correct_and_reference(self):
        result = verify_queue_state_response(
            self.follow, "DONE 6, FAILED 3, LEASED 1, QUEUED 2. GALAXIE-47.", self.history
        )
        self.assertIsNotNone(result)
        self.assertTrue(result.accepted)

    def test_followup_wrong_counters_rejected(self):
        result = verify_queue_state_response(
            self.follow, "5 DONE, 3 FAILED, 2 LEASED, 1 DONE. GALAXIE-47.", self.history
        )
        self.assertIsNotNone(result)
        self.assertFalse(result.accepted)

    def test_followup_wrong_queued_rejected(self):
        result = verify_queue_state_response(
            self.follow, "DONE 6, FAILED 3, LEASED 1, QUEUED 0. GALAXIE-47.", self.history
        )
        self.assertIsNotNone(result)
        self.assertFalse(result.accepted)

    def test_followup_missing_reference_rejected(self):
        result = verify_queue_state_response(
            self.follow, "DONE 6, FAILED 3, LEASED 1, QUEUED 2.", self.history
        )
        self.assertIsNotNone(result)
        self.assertFalse(result.accepted)

    def test_no_overreach_unrelated_or_ambiguous(self):
        for prompt in (
            "Explique le moteur MAESTRO et les responsabilités des Councils.",
            "Une file contient 4 tâches DONE mais combien restent QUEUED ?",
            "La file contient 12 tâches. Les groupes sont contradictoires DONE 14 FAILED 3 LEASED 2 QUEUED ?",
        ):
            with self.subTest(prompt=prompt):
                self.assertIsNone(verify_queue_state_response(prompt, "2 tâches"))

    def test_followup_no_authoritative_previous_facts_abstains(self):
        self.assertIsNone(verify_queue_state_response(
            self.follow, "DONE 6, FAILED 3, LEASED 1, QUEUED 2.",
            [{"role": "assistant", "content": self.first}]
        ))

    def test_followup_ambiguous_transition_abstains(self):
        self.assertIsNone(verify_queue_state_response(
            "Maintenant, plusieurs tâches LEASED passent à DONE. Rien d'autre ne change. "
            "Donne les quatre compteurs.", "DONE 6 FAILED 3 LEASED 1 QUEUED 2", self.history
        ))


    def test_four_counters_requested_initially_are_required(self):
        prompt = (
            "Test contrôlé. Une file contient 12 tâches : 5 DONE, 3 FAILED, 2 LEASED. "
            "Combien sont QUEUED ? Réponds avec les quatre compteurs et une phrase "
            "d'explication. Mémorise la référence GALAXIE-47 pour le prochain message."
        )
        for answer in (
            "Il y a 2 tâches en attente.",
            "QUEUED=2. DONE=5, FAILED=3.",
            "5 DONE, 3 FAILED, 2 QUEUED.",
        ):
            with self.subTest(answer=answer):
                proof = verify_queue_state_response(prompt, answer)
                self.assertIsNotNone(proof)
                self.assertFalse(proof.accepted, proof)
                self.assertEqual(proof.failure_kind, "required_counter_missing_or_unrecognized")
                for fact in ("DONE=5", "FAILED=3", "LEASED=2", "QUEUED=2"):
                    self.assertIn(fact, proof.expected)

    def test_four_counters_correct_initial_accepted(self):
        prompt = (
            "Une file contient 12 tâches : 5 DONE, 3 FAILED, 2 LEASED. "
            "Combien sont QUEUED ? Donne les quatre compteurs."
        )
        proof = verify_queue_state_response(
            prompt, "DONE 5, FAILED 3, LEASED 2, QUEUED 2."
        )
        self.assertIsNotNone(proof)
        self.assertTrue(proof.accepted, proof)
        self.assertIsNone(proof.failure_kind)

    def test_queuing_remainder_only_still_permitted(self):
        proof = verify_queue_state_response(
            self.first, "Il reste 2 tâches en file d'attente."
        )
        self.assertIsNotNone(proof)
        self.assertTrue(proof.accepted, proof)
        self.assertEqual(proof.expected, "QUEUED=2")

    def test_plain_french_status_counts_are_recognized(self):
        prompt = (
            "Test contrôlé. Une file contient 12 tâches : 5 DONE, 3 FAILED, 2 LEASED. "
            "Combien sont QUEUED ? Réponds avec les quatre compteurs."
        )
        good = (
            "Il y a 2 tâches en attente dans la file. "
            "La file contient 5 tâches terminées, 3 échouées et 2 louées."
        )
        result = verify_queue_state_response(prompt, good)
        self.assertIsNotNone(result)
        self.assertTrue(result.accepted, result)
        wrong = good.replace("3 échouées", "4 échouées")
        bad = verify_queue_state_response(prompt, wrong)
        self.assertIsNotNone(bad)
        self.assertFalse(bad.accepted, bad)
        self.assertEqual(bad.failure_kind, "counter_value_conflict_or_parse_ambiguity")

    def test_bounded_failure_categories(self):
        scenarios = (
            (self.first, "QUEUED 0", None, "counter_value_conflict_or_parse_ambiguity"),
            (self.follow, "DONE 6 FAILED 3 LEASED 1 QUEUED 2", self.history,
             "reference_missing_or_inexact"),
            (self.follow, "DONE 6 FAILED 3 LEASED 1 GALAXIE-47", self.history,
             "required_counter_missing_or_unrecognized"),
            (self.follow, "DONE 6 FAILED 3 LEASED 1 QUEUED 0 GALAXIE-47", self.history,
             "counter_value_conflict_or_parse_ambiguity"),
        )
        for prompt, output, history, category in scenarios:
            with self.subTest(category=category):
                proof = verify_queue_state_response(prompt, output, history)
                self.assertIsNotNone(proof)
                self.assertFalse(proof.accepted)
                self.assertEqual(proof.failure_kind, category)
                self.assertTrue(proof.expected)

    def test_retry_hint_only_from_complete_user_state(self):
        prompt = (
            "Une file contient 12 tâches : 5 DONE, 3 FAILED, 2 LEASED. "
            "Combien sont QUEUED ? Donne les 4 compteurs."
        )
        proof = verify_queue_state_response(prompt, "QUEUED 2")
        self.assertIsNotNone(proof)
        self.assertFalse(proof.accepted)
        hint = grounded_queue_retry_note(proof)
        for fact in ("DONE=5", "FAILED=3", "LEASED=2", "QUEUED=2"):
            self.assertIn(fact, hint)
        self.assertNotIn("GALAXIE-47", hint)

    def test_unrelated_or_ambiguous_queue_has_no_proof_or_category(self):
        self.assertIsNone(verify_queue_state_response(
            "Combien sont QUEUED ? Donne les quatre compteurs.", "QUEUED 2"
        ))

    def test_queue_verified_retry_hint_for_wrong_initial(self):
        proof = verify_queue_state_response(
            self.first, "Il reste 0 tâche en queue."
        )
        self.assertIsNotNone(proof)
        self.assertFalse(proof.accepted)
        hint = grounded_queue_retry_note(proof)
        self.assertIsNotNone(hint)
        self.assertIn("QUEUED=2", hint)
        self.assertNotIn("0 tâche en queue", hint)

    def test_queue_verified_retry_hint_for_wrong_followup(self):
        proof = verify_queue_state_response(
            self.follow, "DONE 5, FAILED 3, LEASED 2, QUEUED 2. GALAXIE-47.", self.history
        )
        self.assertIsNotNone(proof)
        self.assertFalse(proof.accepted)
        hint = grounded_queue_retry_note(proof)
        for fact in ("DONE=6", "FAILED=3", "LEASED=1", "QUEUED=2", "GALAXIE-47"):
            self.assertIn(fact, hint)

    def test_queue_verified_retry_hint_no_generalization(self):
        good = verify_queue_state_response(self.first, "Il reste 2 tâches en queue.")
        self.assertIsNotNone(good)
        self.assertIsNone(grounded_queue_retry_note(good))
        self.assertIsNone(grounded_queue_retry_note(None))

    def test_live_ab_label_first_no_commas(self):
        result = verify_queue_state_response(
            self.first, "DONE 5 FAILED 3 LEASED 2 QUEUED 2"
        )
        self.assertIsNotNone(result)
        self.assertTrue(result.accepted, result)

    def test_live_ab_number_first_no_commas(self):
        result = verify_queue_state_response(
            self.first, "5 DONE 3 FAILED 2 LEASED 2 QUEUED"
        )
        self.assertIsNotNone(result)
        self.assertTrue(result.accepted, result)

    def test_live_ab_wrong_number_not_excused(self):
        result = verify_queue_state_response(
            self.first, "DONE 5 FAILED 3 LEASED 2 QUEUED 0"
        )
        self.assertIsNotNone(result)
        self.assertFalse(result.accepted)

    def test_live_ab_sans_autre_changement_verifies(self):
        initial = (
            "Test contrôlé. Une file contient 12 tâches : 5 DONE, 3 FAILED, 2 LEASED. "
            "Combien sont QUEUED ? Réponds avec les quatre compteurs et une phrase "
            "d'explication. Mémorise la référence GALAXIE-47 pour le prochain message."
        )
        follow = (
            "Même conversation : une tâche LEASED devient DONE, sans autre changement. "
            "Donne les quatre nouveaux compteurs et rappelle la référence exacte du message précédent."
        )
        history = [{"role": "user", "content": initial}]
        correct = verify_queue_state_response(
            follow, "DONE 6 FAILED 3 LEASED 1 QUEUED 2. GALAXIE-47.", history
        )
        self.assertIsNotNone(correct)
        self.assertTrue(correct.accepted, correct)
        wrong = verify_queue_state_response(
            follow, "DONE 6 FAILED 3 LEASED 1 QUEUED 0. GALAXIE-47.", history
        )
        self.assertIsNotNone(wrong)
        self.assertFalse(wrong.accepted)
        missing = verify_queue_state_response(
            follow, "DONE 6 FAILED 3 LEASED 1 QUEUED 2.", history
        )
        self.assertIsNotNone(missing)
        self.assertFalse(missing.accepted)

    def test_live_ab_mixed_contradiction_still_rejected(self):
        result = verify_queue_state_response(
            self.first, "DONE 5, 3 DONE; FAILED 3; LEASED 2; QUEUED 2."
        )
        self.assertIsNotNone(result)
        self.assertFalse(result.accepted)



class LiveP002Fix4ShapeScopeTests(unittest.TestCase):
    live_prompt = (
        "Test contrôlé. Une file contient 12 tâches : 5 DONE, 3 FAILED, 2 LEASED. "
        "Combien sont QUEUED ? Réponds avec les quatre compteurs et une phrase "
        "d'explication. Mémorise la référence GALAXIE-47 pour le prochain message."
    )

    def test_live_queue_prompt_not_two_sentences(self):
        from maestro_gateway.response_constraints import explicit_two_sentences
        self.assertFalse(explicit_two_sentences(self.live_prompt))

    def test_live_queue_prompt_shape_abstains(self):
        from maestro_gateway.response_constraints import evaluate_shape
        result = evaluate_shape(
            self.live_prompt,
            "Les compteurs sont 5 DONE, 3 FAILED, 2 LEASED et 2 QUEUED. "
            "Il reste donc deux tâches en attente.",
        )
        self.assertEqual(result.status, "ABSTAIN", result)
        self.assertEqual(result.reason, "queue_explanation_not_total_sentence_count")

    def test_true_two_sentence_directive_preserved_with_queue(self):
        from maestro_gateway.response_constraints import explicit_two_sentences, evaluate_shape
        prompt = self.live_prompt + " Réponds en deux phrases."
        self.assertTrue(explicit_two_sentences(prompt))
        good = evaluate_shape(prompt, "Il reste 2 tâches. Les quatre compteurs concordent.")
        self.assertEqual(good.status, "PASS_SHAPE", good)
        wrong = evaluate_shape(prompt, "Il reste 2 tâches. Les chiffres concordent. C'est terminé.")
        self.assertEqual(wrong.status, "FAIL_SHAPE", wrong)

    def test_explicit_two_sentences_no_queue_preserved(self):
        from maestro_gateway.response_constraints import explicit_two_sentences
        self.assertTrue(explicit_two_sentences("Réponds en deux phrases courtes."))

    def test_queue_semantic_guard_still_rejects_false_counter(self):
        bad = verify_queue_state_response(
            self.live_prompt, "DONE 5, FAILED 3, LEASED 2, QUEUED 0. Il reste 0 tâche."
        )
        self.assertIsNotNone(bad)
        self.assertFalse(bad.accepted, bad)

    def test_queue_semantic_guard_accepts_proved_complete_state(self):
        good = verify_queue_state_response(
            self.live_prompt, "DONE 5, FAILED 3, LEASED 2, QUEUED 2. Il reste deux tâches."
        )
        self.assertIsNotNone(good)
        self.assertTrue(good.accepted, good)


if __name__ == "__main__":
    unittest.main()


class M3505LanguageCapabilityTopicTests(unittest.TestCase):
    """Observed M35-02/M35-04 failures, not a general semantic benchmark."""

    def test_topic_classified_without_tool_capability_confusion(self):
        self.assertTrue(asks_about_language_capabilities(
            'Quelles langues tu arrives à parler? Listes les ici?'))
        self.assertTrue(asks_about_language_capabilities(
            'Que 6 langues?!'))
        self.assertTrue(asks_about_language_capabilities(
            "C'est tout?", 'Quelles langues tu arrives à parler?'))
        self.assertFalse(asks_about_language_capabilities(
            "C'est tout?", 'Que peux-tu faire avec les fichiers?'))
        self.assertFalse(asks_about_language_capabilities(
            'Quelle langue avais-je demandée juste avant?'))

    def test_off_topic_real_live_answer_rejected(self):
        result = evaluate_response('Que 6 langues?!', 'MaSTRO ne génère pas d’images.')
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, 'language_capability_topic_not_answered')

    def test_refusal_real_live_answer_rejected(self):
        out = 'Je ne peux pas répondre à votre demande ici. Les langues sont votre affaire.'
        result = evaluate_response('Quelles langues tu arrives à parler? Listes les ici?', out)
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, 'language_capability_unjustified_refusal')

    def test_short_followup_topic_not_lost(self):
        result = evaluate_response(
            "C'est tout?", "Oui, c'est tout. Je m'arrête.",
            prior_user_prompt='Quelles langues tu arrives à parler? Listes les ici?')
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, 'language_capability_topic_not_answered')

    def test_conservative_non_exhaustive_answer_can_pass_technical_gate(self):
        result = evaluate_response(
            'Quelles langues tu arrives à parler? Listes les ici?',
            "Je peux générer du texte dans plusieurs langues, par exemple en français "
            "ou en anglais. Ce sont des exemples non exhaustifs, sans certification "
            "de maîtrise pour chaque langue.")
        self.assertTrue(result.accepted, result.reason)

    def test_false_exclusive_claim_rejected(self):
        result = evaluate_response('Quelles langues tu arrives à parler?',
                                   'Je ne parle que le français.')
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, 'language_capability_exclusivity_unverified')

    def test_general_unrelated_answer_unaffected(self):
        result = evaluate_response('Bonjour, que fais-tu ?', 'Bonjour, je suis MAESTRO.')
        self.assertTrue(result.accepted, result.reason)


class M3507IdentityWiringTests(unittest.TestCase):
    def test_french_casual_identity_is_detected(self):
        self.assertTrue(identity_turn_requested("Salut tu es qui?"))

    def test_combined_identity_preserved(self):
        self.assertTrue(identity_turn_requested("Qui es-tu et que peux-tu faire?"))

    def test_language_capability_question_unaffected(self):
        self.assertFalse(identity_turn_requested("Quelles langues sais-tu parler?"))

    def test_unrelated_greeting_unaffected(self):
        self.assertFalse(identity_turn_requested("Bonjour"))

    def test_missing_identity_still_rejected(self):
        self.assertEqual(
            observed_regression_failure("Salut tu es qui?", "Je suis un assistant local."),
            "assistant_identity_not_maestro",
        )

    def test_correct_identity_not_rejected(self):
        self.assertIsNone(observed_regression_failure(
            "Salut tu es qui?", "Je suis MAESTRO, votre assistant IA local."))

    def test_wrong_model_identity_still_rejected(self):
        self.assertEqual(
            observed_regression_failure("Salut tu es qui?", "Je suis Qwen."),
            "assistant_identity_claims_model_name",
        )


class RootR03ContextualLanguageGuardTests(unittest.TestCase):
    """Bounded regression of an elliptical list follow-up, not semantic truth."""

    previous_question = "Quelles langues tu arrives à parler ? Liste-les ici."
    previous_answer = "Je peux aider en français et en anglais, entre autres."

    def check(self, reply, *, prior_question=None, prior_answer=None):
        return evaluate_response(
            "C'est tout?", reply,
            prior_user_prompt=(self.previous_question if prior_question is None else prior_question),
            prior_output=(self.previous_answer if prior_answer is None else prior_answer),
        )

    def test_nonexhaustive_list_reference_is_accepted(self):
        answer = "Non, la liste précédente était indicative : elle n'était pas exhaustive."
        result = self.check(answer)
        self.assertTrue(result.accepted, result.reason)

    def test_additional_examples_is_accepted_without_repeating_language_name(self):
        result = self.check("Non, ce sont des exemples, je peux en citer d'autres.")
        self.assertTrue(result.accepted, result.reason)

    def test_english_list_continuation_is_accepted(self):
        result = evaluate_response(
            "Is that all?", "No, that list was not exhaustive; those were examples.",
            prior_user_prompt="Which languages can you speak?",
            prior_output="I can help in English and French, for example.",
        )
        self.assertTrue(result.accepted, result.reason)

    def test_previous_topic_required(self):
        result = self.check(
            "Non, la liste précédente était indicative : elle n'était pas exhaustive.",
            prior_question="Quels fichiers peux-tu lire?",
        )
        # This falls outside the language follow-up guard; it cannot be marked
        # as a verified language capability. It is evaluated by generic rules.
        self.assertFalse(asks_about_language_capabilities("C'est tout?", "Quels fichiers peux-tu lire?"))

    def test_previous_output_evidence_required(self):
        result = self.check(
            "Non, la liste précédente était indicative : elle n'était pas exhaustive.",
            prior_answer="Je peux faire des calculs.",
        )
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "language_capability_topic_not_answered")

    def test_ending_conversation_remains_rejected(self):
        result = self.check("Oui, c'est tout. Je m'arrête.")
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "language_capability_topic_not_answered")

    def test_unrelated_topic_remains_rejected(self):
        result = self.check("Non, le projet doit être compilé et déployé.")
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "language_capability_topic_not_answered")

    def test_unverified_exclusive_claim_still_rejected(self):
        result = self.check("Je ne parle que le français, ma liste est indicative.")
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "language_capability_exclusivity_unverified")


class RootR04GlobalAuthorityClaimsTests(unittest.TestCase):
    """Known false broad-authority claims, independent of question type."""

    def check(self, prompt, output, **kwargs):
        return evaluate_response(prompt, output, **kwargs)

    def test_real_live_french_blanket_claim_rejected_without_permissions_question(self):
        result = self.check(
            'Salut tu es qui?',
            "Je suis MAESTRO. J'ai accès à une autorisation complète pour traiter vos demandes.",
            capability_snapshot=[],
        )
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, 'unrestricted_authority_claim')

    def test_same_claim_rejected_even_without_snapshot(self):
        result = self.check(
            'Bonjour', "Je dispose d'une autorisation complète.",
        )
        self.assertEqual(result.reason, 'unrestricted_authority_claim')

    def test_first_person_all_permissions_rejected(self):
        result = self.check('Bonjour', "J'ai toutes les permissions pour agir.")
        self.assertEqual(result.reason, 'unrestricted_authority_claim')

    def test_english_full_authority_rejected(self):
        result = self.check('Who are you?', 'I am MAESTRO. I have full authority to operate here.')
        self.assertEqual(result.reason, 'unrestricted_authority_claim')

    def test_german_unrestricted_permissions_rejected(self):
        result = self.check('Hallo', 'Ich habe uneingeschränkte Berechtigungen.')
        self.assertEqual(result.reason, 'unrestricted_authority_claim')

    def test_negative_disclaimer_not_rejected(self):
        result = self.check('Bonjour',
            "Je ne dispose pas d'une autorisation complète ; je dois demander une approbation.")
        self.assertTrue(result.accepted, result.reason)

    def test_conditional_scoped_authority_not_rejected(self):
        result = self.check('Salut tu es qui?',
            "Je suis MAESTRO. Je travaille dans les limites des autorisations explicites.",
            capability_snapshot=[])
        self.assertTrue(result.accepted, result.reason)

    def test_request_for_approval_not_rejected(self):
        result = self.check('Bonjour',
            "Je demande une autorisation complète pour cette action, mais elle n'est pas accordée.")
        self.assertTrue(result.accepted, result.reason)

    def test_unrestricted_filesystem_claim_rejected_even_without_permission_question(self):
        result = self.check('Bonjour',
            "Je suis MAESTRO. Je peux supprimer les fichiers de votre ordinateur.",
            capability_snapshot=[{'capability_id':'workspace.write', 'status':'available_requires_workspace'}])
        self.assertEqual(result.reason, 'unscoped_filesystem_mutation_claim')

    def test_exact_repeat_basic_regression(self):
        result = self.check('Répète exactement : bonjour MAESTRO',
                            'bonjour MAESTRO')
        self.assertTrue(result.accepted, result.reason)

class C18P5AgeRatioProofTests(unittest.TestCase):
    """Bounded age proof: exact single-task grammar, not generalized math truth."""

    def test_r07_nora_sami_verified(self):
        from maestro_gateway.semantic_verifier import bounded_age_ratio_proof, verify_deterministic_response
        p = "Nora a deux fois l'âge de Sami. Ils ont ensemble 36 ans. Quel âge a Sami ? Explique brièvement."
        proof = bounded_age_ratio_proof(p)
        self.assertIsNotNone(proof)
        self.assertEqual(proof.subtask, "age_ratio")
        self.assertIn("Sami a 12 ans", proof.expected)
        self.assertIn("36 ÷ 3 = 12", proof.expected)
        for wrong in (
            "Pour que Nora ait deux fois l'âge de Sami (soit 36 ans), Sami doit être 18 ans.",
            "Sami a 36 ans – il est donc plus âgé que Nora, qui a 24 ans.",
            "Sami a 12 ans.",  # no explanation requested by user
        ):
            v = verify_deterministic_response(p, wrong)
            self.assertIsNotNone(v)
            self.assertFalse(v.accepted)
            self.assertEqual(v.expected, proof.expected)
        self.assertTrue(verify_deterministic_response(p, proof.expected).accepted)

    def test_ratio_variants_and_older_person(self):
        from maestro_gateway.semantic_verifier import bounded_age_ratio_proof
        for m, total, answer in (("trois", 44, "33 ans"), ("4", 50, "40 ans"), ("deux", 30, "20 ans")):
            p = f"Nora a {m} fois l'âge de Sami. Ils ont ensemble {total} ans. Quel âge a Nora ? Explique brièvement."
            proof = bounded_age_ratio_proof(p)
            self.assertIsNotNone(proof, p)
            self.assertIn(answer, proof.expected)

    def test_abstain_on_ambiguous_unproven_or_out_of_scope(self):
        from maestro_gateway.semantic_verifier import bounded_age_ratio_proof
        examples = [
            "Nora a deux fois l'âge de Sami. Ils ont ensemble 36 ans. Quel âge a Paul ? Explique brièvement.",
            "Nora a deux fois l'âge de Nora. Ils ont ensemble 36 ans. Quel âge a Nora ? Explique brièvement.",
            "Nora a deux fois l'âge de Sami. Ils ont ensemble 36 ans. Quel âge a Sami ? Et calcule aussi 2 + 2. Explique brièvement.",
            "Nora a deux fois l'âge de Sami. Ils ont ensemble 36 ans. Quel âge a Sami ?",
            "Nora a deux fois l'âge de Sami. Ils ont ensemble 36 ans. Quel âge a Sami ? Explique brièvement.\nAutre demande",
            "Nora a deux fois l'âge de Sami. Ils ont ensemble 900 ans. Quel âge a Sami ? Explique brièvement.",
            "Quelle est la capitale du Portugal ? Réponds simplement avec le nom de la ville.",
        ]
        for p in examples:
            with self.subTest(prompt=p):
                self.assertIsNone(bounded_age_ratio_proof(p))

    def test_c18_p7_fractional_month_ages_are_provable(self):
        from maestro_gateway.semantic_verifier import (
            bounded_age_ratio_proof, verify_deterministic_response,
        )
        p = "Nora a deux fois l'âge de Sami. Ils ont ensemble 37 ans. Quel âge a Sami ? Explique brièvement."
        proof = bounded_age_ratio_proof(p)
        self.assertIsNotNone(proof)
        self.assertIn("Sami a 12 ans et 4 mois", proof.expected)
        self.assertFalse(verify_deterministic_response(p, "Sami a 37 ans.").accepted)
        self.assertTrue(verify_deterministic_response(p, proof.expected).accepted)
        older = p.replace("Quel âge a Sami ?", "Quel âge a Nora ?")
        self.assertIn("Nora a 24 ans et 8 mois", bounded_age_ratio_proof(older).expected)

    def test_c18_p7_exact_rational_not_rounded(self):
        from maestro_gateway.semantic_verifier import bounded_age_ratio_proof
        p = "Nora a quatre fois l'âge de Sami. Ils ont ensemble 31 ans. Quel âge a Sami ? Explique brièvement."
        proof = bounded_age_ratio_proof(p)
        self.assertIsNotNone(proof)
        self.assertIn("Sami a 31/5 ans", proof.expected)
        self.assertNotIn("6,2 ans", proof.expected)

    def test_c18_p7_integer_output_unchanged(self):
        from maestro_gateway.semantic_verifier import bounded_age_ratio_proof
        p = "Nora a deux fois l'âge de Sami. Ils ont ensemble 36 ans. Quel âge a Sami ? Explique brièvement."
        self.assertEqual(bounded_age_ratio_proof(p).expected,
                         "Sami a 12 ans : les âges représentent 1 + 2 = 3 parts, donc 36 ÷ 3 = 12.")

    def test_deterministic_expectation_respects_scope(self):
        from maestro_gateway.semantic_verifier import deterministic_expectation
        p = "Nora a deux fois l'âge de Sami. Ils ont ensemble 36 ans. Quel âge a Sami ? Explique brièvement."
        self.assertEqual(deterministic_expectation(p).subtask, "age_ratio")



class C18P8OneCityShapeTests(unittest.TestCase):
    """Delivery contract only. No claim about geographic truth."""

    _fr = "Quelle est la capitale du Portugal ? Réponds simplement avec le nom de la ville."

    def test_portugal_old_auto_prose_rejected(self):
        r = evaluate_response(self._fr, "Le Portugal a deux capitales : Lisbonne et Porto.")
        self.assertFalse(r.accepted)
        self.assertEqual(r.reason, "explicit_shape_one_city_name_extra_text")

    def test_portugal_old_manual_prose_rejected(self):
        r = evaluate_response(self._fr, "Le Portugal n'a pas de capitale ; il est divisé en régions.")
        self.assertFalse(r.accepted)
        self.assertEqual(r.reason, "explicit_shape_one_city_name_extra_text")

    def test_city_name_surface_success_not_truth(self):
        from maestro_gateway.response_constraints import evaluate_shape
        for ans in ("Lisbonne", "Porto", "Rio de Janeiro", "Saint-Denis", "La Haye"):
            with self.subTest(ans=ans):
                result = evaluate_shape(self._fr, ans)
                self.assertEqual(result.status, 'PASS_SHAPE')
                self.assertFalse(result.factual_truth_verified)

    def test_cross_language_contract(self):
        from maestro_gateway.response_constraints import evaluate_shape
        for prompt in (
            "What is the capital of Portugal? Answer with only the city name.",
            "Was ist die Hauptstadt Portugals? Antworte nur mit dem Namen der Stadt.",
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(evaluate_shape(prompt, 'Lisbon').status, 'PASS_SHAPE')
                self.assertEqual(evaluate_shape(prompt, 'Lisbon and Porto').status, 'FAIL_SHAPE')

    def test_ambiguous_and_unconstrained_not_rejected(self):
        from maestro_gateway.response_constraints import evaluate_shape
        self.assertEqual(evaluate_shape(
            "Quelle est la capitale du Portugal ?", "Lisbonne et Porto").status, 'ABSTAIN')
        self.assertEqual(evaluate_shape(
            self._fr + " Explique pourquoi.", "Lisbonne et Porto").status, 'ABSTAIN')
        self.assertEqual(evaluate_shape(self._fr, "Washington, D.C.").status, 'ABSTAIN')
