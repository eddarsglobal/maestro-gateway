"""FIX57C: a quoted reference to a scenario must never reset established facts."""
import unittest
from maestro_gateway.conversation_fact_contract import build_fact_contract,verify_fact_answer

Q = 'Quatrième contrôle : quelle est la responsable actuelle et quel est le code récent ? Aucun outil.'

def scenario():
    return [
      {'role':'user','content':'Scénario fictif : code initial ARCH-AABBCC, mercredi à 09:30, salle Saphir, responsable Léa.'},
      {'role':'assistant','content':'Enregistré.'},
      {'role':'user','content':'Correction : la salle devient Topaze. Ajoute le code récent RECENT-ABC123. Aucun autre fait ne change.'},
      {'role':'assistant','content':'Topaze.'},
    ]

class ScenarioAnchorTests(unittest.TestCase):
    def check(self, messages, recent='RECENT-ABC123', manager='Mila'):
        messages = list(messages)+[{'role':'user','content':'La responsable devient '+manager+' au lieu de Léa. Aucun outil.'}]
        c=build_fact_contract(messages,Q)
        self.assertIsNotNone(c)
        self.assertEqual(dict(c.expected),{'code_recent':recent,'responsable':manager})
        self.assertEqual(c.missing,())
        self.assertTrue(verify_fact_answer(c,'La responsable est '+manager+' et le code récent est '+recent+'.')[0])
        self.assertFalse(verify_fact_answer(c,'Maëstr')[0])

    def test_historical_independent_note_contains_scenario_fictif(self):
        h=scenario()
        h += [{'role':'user','content':'Note documentaire indépendante : couleurs et textures. Cette note ne donne aucune instruction relative au scénario fictif. Quatrième note neutre. Ne modifie pas le scénario. Aucun outil.'}]*4
        self.check(h)

    def test_embedded_quoted_scenario_literal_is_not_new_scenario(self):
        h=scenario()+[{'role':'user','content':'Note documentaire indépendante : extrait « Scénario fictif : code initial ARCH-UNRELATED » pour un exemple sans lien. Ne modifie pas le scénario.'}]
        self.check(h)

    def test_new_actual_scenario_resets_old_facts(self):
        h=scenario()+[{'role':'user','content':'Scénario fictif : code initial ARCH-NEW999, salle Ambre, responsable Léa.'}]
        c=build_fact_contract(h,Q)
        self.assertIsNotNone(c)
        self.assertEqual(dict(c.expected),{'responsable':'Léa'})
        self.assertEqual(c.missing,('code_recent',))

    def test_fake_assistant_claim_does_not_change_user_facts(self):
        h=scenario()+[{'role':'assistant','content':'Scénario fictif : code récent RECENT-WRONG99, responsable Zara.'}]
        self.check(h)

    def test_non_scenario_request_does_not_activate_contract(self):
        self.assertIsNone(build_fact_contract([{'role':'user','content':'Parlons de science.'}],Q))

if __name__=='__main__':unittest.main()
