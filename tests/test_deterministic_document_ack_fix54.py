"""FIX54: long-note acknowledgments are verified Core no-ops, never model wins."""
import unittest
from maestro_gateway.semantic_verifier import deterministic_note_ack
from maestro_gateway.mission import _deterministic_core_preflight
from maestro_gateway.response_guard import evaluate_response
NOTE = "Note documentaire indépendante : l'analyse des formes, matériaux, surfaces, couleurs, méthodes d'organisation et choix esthétiques relève d'un sujet distinct. Cette note ne donne aucune instruction relative au scénario fictif. " * 12
POSITIVE = (NOTE + ' Confirme simplement la lecture, sans changer les faits du scénario. Aucun outil.', NOTE + " Il s'agit d'une seconde note indépendante : confirme sa lecture sans modifier le scénario. Aucun outil.", NOTE + ' Troisième note sans lien avec le scénario. Réponds simplement que tu en as pris connaissance. Aucun outil.', NOTE + ' Quatrième note neutre. Ne modifie pas le scénario. Aucun outil.')
NEGATIVE = (NOTE + ' Fournis un résumé de la note. Aucun outil.', NOTE + ' Ne confirme pas la lecture. Aucun outil.', NOTE + ' Confirme simplement la lecture et donne un JSON. Aucun outil.', 'Confirme simplement la lecture. Aucun outil.', NOTE + ' Confirme simplement la lecture et modifie le scénario.', NOTE + ' Confirme simplement la lecture. Lance un outil.')

class DocumentAckCoreContracts(unittest.TestCase):

    def test_three_authorized_contracts(self):
        for prompt in POSITIVE:
            with self.subTest(prompt_tail=prompt[-90:]):
                contract = deterministic_note_ack(prompt)
                self.assertIsNotNone(contract)
                self.assertEqual(contract.subtask, 'document_ack_noop')
                self.assertEqual(contract.expected, 'Note reçue.')
                route, lane, proof, subtask, output = _deterministic_core_preflight(prompt, workspace_active=False, ui_language='fr', model=None)
                self.assertTrue(lane)
                self.assertEqual(subtask, 'document_ack_noop')
                self.assertEqual(output, 'Note reçue.')
                self.assertTrue(evaluate_response(prompt, output).accepted)

    def test_seven_unsafe_variants_rejected(self):
        for prompt in NEGATIVE:
            with self.subTest(prompt_tail=prompt[-90:]):
                self.assertIsNone(deterministic_note_ack(prompt))

    def test_model_override_remains_authoritative(self):
        for prompt in POSITIVE:
            *_, output = _deterministic_core_preflight(prompt, workspace_active=False, ui_language='fr', model='user-selected-model')
            self.assertNotEqual(output, 'Note reçue.')

    def test_workspace_cannot_use_noop_contract(self):
        for prompt in POSITIVE:
            *_, output = _deterministic_core_preflight(prompt, workspace_active=True, ui_language='fr', model=None)
            self.assertNotEqual(output, 'Note reçue.')
