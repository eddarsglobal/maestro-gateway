"""FIX56: documented no-op and explicit reference update contradiction controls."""
import unittest
from maestro_gateway.semantic_verifier import deterministic_note_ack
from maestro_gateway.mission import _deterministic_core_preflight
from maestro_gateway.response_guard import evaluate_response

NOTE = ("Note documentaire indépendante : l'analyse des formes, matériaux, surfaces, "
        "couleurs, méthodes d'organisation et choix esthétiques relève d'un sujet distinct. "
        "Cette note ne donne aucune instruction relative au scénario fictif. ")*12
PASSIVE=NOTE+' Quatrième note neutre. Ne modifie pas le scénario. Aucun outil.'
REQ='Ajoute le dossier de référence « Orion » au scénario. Les autres faits restent inchangés. Aucun outil.'
BAD=(
    "Il n'y a pas de dossier de référence « Orion » dans ce scénario.",
    "Je n'ai pas ajouté le dossier Orion.",
    "Aucun dossier Orion n'existe.",
    "Le dossier Orion n'est pas ajouté.",
    "Le code Orion est noté.",
    "Orion.",
    "Je refuse d'ajouter Orion.",
    "Le dossier Vega a été ajouté.",
)
GOOD=(
    'Le dossier de référence « Orion » a été ajouté au scénario.',
    'Orion est désormais inclus dans le scénario.',
    "J'ai pris en compte le dossier Orion.",
)

class DeterministicPassiveNoteTests(unittest.TestCase):
    def test_safe_passive_noop_with_zero_model(self):
        p=deterministic_note_ack(PASSIVE)
        self.assertIsNotNone(p)
        self.assertEqual(p.subtask,'document_ack_noop')
        self.assertEqual(p.expected,'Note reçue.')
        _,lane,contract,subtask,answer=_deterministic_core_preflight(
            PASSIVE,workspace_active=False,ui_language='fr',model=None)
        self.assertTrue(lane)
        self.assertEqual(subtask,'document_ack_noop')
        self.assertEqual(answer,'Note reçue.')
        self.assertTrue(evaluate_response(PASSIVE,answer).accepted)

    def test_noop_negative_scopes(self):
        for suffix in (
            'Quatrième note neutre. Résume la note. Aucun outil.',
            'Quatrième note neutre. Ne modifie pas le scénario et produis un JSON. Aucun outil.',
            'Quatrième note neutre. Modifie le scénario. Aucun outil.',
            'Quatrième note neutre. Ne modifie pas le scénario. Lance un outil.',
            'Quatrième note neutre. Ne modifie pas le scénario. Aucun outil. Donne un plan.',
        ):
            with self.subTest(suffix=suffix):
                self.assertIsNone(deterministic_note_ack(NOTE+suffix))
        self.assertIsNone(deterministic_note_ack('Quatrième note neutre. Ne modifie pas le scénario. Aucun outil.'))

    def test_no_bypass_of_override_or_workspace(self):
        for kwargs in (
            {'workspace_active':True,'ui_language':'fr','model':None},
            {'workspace_active':False,'ui_language':'fr','model':'selected-model'},
        ):
            *_, output=_deterministic_core_preflight(PASSIVE,**kwargs)
            self.assertNotEqual(output,'Note reçue.')

class ScenarioReferenceIntegrityTests(unittest.TestCase):
    def test_contradiction_rejected(self):
        for answer in BAD:
            with self.subTest(answer=answer):
                q=evaluate_response(REQ,answer)
                self.assertFalse(q.accepted)
                self.assertEqual(q.reason,'scenario_reference_update_mismatch')

    def test_valid_updates_accepted(self):
        for answer in GOOD:
            with self.subTest(answer=answer):
                self.assertTrue(evaluate_response(REQ,answer).accepted)

    def test_out_of_scope(self):
        question='Que signifie Orion en astronomie ?'
        self.assertNotEqual(evaluate_response(question,'Orion est une constellation.').reason,
                            'scenario_reference_update_mismatch')
