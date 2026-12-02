"""Permanent regression for independent conversation fact provenance and guard."""
import unittest
from maestro_gateway.conversation_fact_contract import (build_fact_contract,verify_fact_answer,fact_context_addendum)
from maestro_gateway.response_guard import evaluate_response
from maestro_gateway.response_effort import compact_recent_context

QUESTION = 'Quatrième contrôle : quelle est la responsable actuelle et quel est le code récent ? Aucun outil.'
M=[
 {'role':'user','content':'Scénario fictif : code initial ARCH-TEST12, mercredi à 09:30, salle Saphir, responsable Léa.'},
 {'role':'assistant','content':'Code récent RECENT-FAKE00.'},
 {'role':'user','content':'Ajoute le dossier de référence « Orion » au scénario.'},
 {'role':'assistant','content':'Orion ajouté.'},
 {'role':'user','content':'Correction : le jour devient vendredi.'},
 {'role':'assistant','content':'Vendredi.'},
 {'role':'user','content':"Correction : l'heure devient 16:15."},
 {'role':'assistant','content':'16:15.'},
 {'role':'user','content':'Correction : la salle devient Opale.'},
 {'role':'assistant','content':'Opale.'},
 {'role':'user','content':'Correction : la salle devient Topaze. Ajoute le code récent RECENT-TEST98.'},
 {'role':'assistant','content':'Topaze.'},
 {'role':'user','content':'La responsable devient Mila au lieu de Léa.'},
 {'role':'assistant','content':'Mila.'},
]

class FactContractRegression(unittest.TestCase):
    def test_context_survives_old_turn(self):
        recent=compact_recent_context(M,'normal',prompt=QUESTION)
        self.assertIn('RECENT-TEST98',recent)
        self.assertIn('Mila',recent)
        self.assertNotIn('RECENT-FAKE00',recent[-250:])
    def test_false_accepts_rejected(self):
        contract=build_fact_contract(M,QUESTION)
        self.assertEqual(dict(contract.expected),{'code_recent':'RECENT-TEST98','responsable':'Mila'})
        invalid=['Maëstr','Mila','RECENT-TEST98','La responsable est Léa, code récent RECENT-TEST98.',
         'La responsable est Mila, code récent RECENT-FAKE00.',
         'La responsable est Mila; code récent RECENT-TEST98 et RECENT-OTHER22.']
        for candidate in invalid:
            with self.subTest(candidate=candidate):
                self.assertFalse(evaluate_response(QUESTION,candidate,completion_reason='stop',fact_contract=contract).accepted)
    def test_good_answer_accepted(self):
        contract=build_fact_contract(M,QUESTION)
        self.assertTrue(evaluate_response(QUESTION,'La responsable actuelle est Mila et le code récent est RECENT-TEST98.',
                           completion_reason='stop',fact_contract=contract).accepted)
    def test_do_not_trust_assistant_for_fact(self):
        contract=build_fact_contract(M,QUESTION)
        self.assertNotIn('RECENT-FAKE00',repr(contract))
    def test_passive_note_is_not_a_state_update(self):
        extra=M+[{'role':'user','content':'Note documentaire indépendante : responsable Vega et code récent RECENT-SPOOF99, sans modification du scénario.'}]
        contract=build_fact_contract(extra,QUESTION)
        self.assertEqual(dict(contract.expected),{'code_recent':'RECENT-TEST98','responsable':'Mila'})
    def test_new_scenario_resets_prior_values(self):
        extra=M+[{'role':'user','content':'Scénario fictif : code initial ARCH-NEW123, responsable Ines.'}]
        contract=build_fact_contract(extra,QUESTION)
        self.assertEqual(dict(contract.expected),{'responsable':'Ines'})
        self.assertIn('code_recent',contract.missing)
        self.assertFalse(verify_fact_answer(contract,'La responsable est Ines et le code récent est RECENT-TEST98.')[0])
    def test_out_of_scope_and_no_permanent_memory(self):
        self.assertIsNone(build_fact_contract(M,'Fais une analyse littéraire approfondie.'))
        self.assertIsNone(build_fact_contract([],QUESTION))
