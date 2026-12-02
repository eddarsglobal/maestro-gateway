"""Conservative, replayable conversation fact contracts for MAESTRO DIRECT.

Facts are extracted only from USER utterances in the current conversation. This
module is pure: no persistence, no model, no tools, no credentials, no networking.
Unsupported narratives are not asserted as facts.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
from typing import Any

FIELDS = ('code_initial', 'code_recent', 'jour', 'heure', 'salle', 'responsable', 'dossier')
LABELS = {'code_initial': 'code initial', 'code_recent': 'code récent', 'jour':'jour',
          'heure':'heure', 'salle':'salle','responsable':'responsable','dossier':'dossier'}
_TOKEN = r'[A-Z0-9][A-Z0-9-]{2,40}'
_NAME = r'[A-ZÀ-ÖØ-Ý][\wÀ-ÿ-]{1,35}'
_DAY = r'(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)'
_TIME = r'\b(?:[01]?\d|2[0-3]):[0-5]\d\b'


def _fold(value: str) -> str:
    t = unicodedata.normalize('NFD', value.casefold())
    return ''.join(ch for ch in t if unicodedata.category(ch) != 'Mn')


def _last_match(pattern: str, text: str, flags: int = re.I) -> str | None:
    matches = list(re.finditer(pattern, text, flags))
    return matches[-1].group('value') if matches else None


def _claims(message: str) -> dict[str, str]:
    """Extract ONLY explicit bounded literals, not assistant paraphrases."""
    text = str(message or '')
    claims: dict[str, str] = {}
    for field, code_type in [('code_initial','ARCH'),('code_recent','RECENT')]:
        value = _last_match(
            rf'\bcode\s+{("initial" if field == "code_initial" else "r[eé]cent")}\b'
            rf'[^.\n]{{0,35}}?\b(?P<value>{code_type}-{_TOKEN})\b', text)
        if value:
            claims[field] = value
    # Latest declarative update in an utterance wins; avoid "au lieu de" old values.
    for field, pattern in (
        ('responsable',rf'\bresponsable\s+(?:(?:actuelle?)\s+)?(?:devient|est|sera|:)?\s*(?P<value>{_NAME})\b'),
        ('salle',rf'\bsalle\s+(?:devient|est|sera|:)?\s*(?P<value>{_NAME})\b'),
        ('dossier',rf'\bdossier\s+(?:de\s+r[eé]f[eé]rence\s*)?[«"“]?\s*(?P<value>{_NAME})\s*[»"”]?'),
        ('jour',rf'\b(?:jour\s+(?:devient|est|sera|:)?\s*|\ble\s+)(?P<value>{_DAY})\b'),
        ('heure',rf'\bheure\s+(?:devient|est|sera|:)?\s*(?P<value>{_TIME})'),
    ):
        value = _last_match(pattern,text)
        if value:
            claims[field] = value
    if 'heure' not in claims:
        value = _last_match(r'\b(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\s+[aà]\s*(?P<value>'+_TIME+')',text)
        if value: claims['heure'] = value
    return claims


def _requested_fields(prompt: str) -> tuple[str, ...]:
    text = _fold(str(prompt or ''))
    # Only explicit factual recall questions; not edits, narratives, general queries.
    if not ('?' in text or re.search(r'\b(?:controle|rappelle|indique|donne)\b',text)):
        return ()
    if not re.search(r'\b(?:quel|quelle|quels|quelles|controle|rappelle|indique)\b',text):
        return ()
    if re.search(r'\b(?:ajoute|modifie|corrige|devient|remplace|supprime|efface|outil|execute)\b',
                 re.sub(r'\baucun outil\b','',text)):
        return ()
    matched=[]
    for field, pattern in (
        ('code_initial',r'\bcode\s+initial\b'),('code_recent',r'\bcode\s+recent\b'),
        ('jour',r'\bjour\b'),('heure',r'\bheure\b'),('salle',r'\bsalle\b'),
        ('responsable',r'\bresponsable\b'),('dossier',r'\bdossier\b'),
    ):
        if re.search(pattern,text):matched.append(field)
    return tuple(matched) if 1 <= len(matched) <= 7 else ()


@dataclass(frozen=True)
class FactContract:
    expected: tuple[tuple[str, str], ...]
    evidence_turns: tuple[tuple[str, int], ...]
    missing: tuple[str, ...]


def build_fact_contract(messages: list[dict[str, Any]], prompt: str) -> FactContract | None:
    requested = _requested_fields(prompt)
    if not requested:
        return None
    # Scope to conversation with an actual user-authored structured fictional scenario.
    user_msgs = [str(x.get('content') or '') for x in messages
                 if str(x.get('role') or '').casefold() == 'user']
    anchors=[i for i,m in enumerate(user_msgs)
             if re.match(r'^\s*sc[eé]nario\s+fictif\s*:',m,re.I)]
    if not anchors:
        return None
    # The most recent explicitly introduced scenario resets prior fictional state.
    start=anchors[-1]
    state: dict[str,tuple[str,int]]={}
    for i,msg in enumerate(user_msgs[start:],start+1):
        # Passive unrelated documents can mention names/codes as examples. They
        # never mutate scenario facts. Do not treat their prose as corrections.
        if re.search(r'\b(?:note\s+(?:documentaire|ind[eé]pendante|neutre)|note\s+sans\s+lien)\b',
                     msg[:160],re.I):
            continue
        for k,v in _claims(msg).items():
            state[k]=(v,i)
    expected=tuple((k,state[k][0]) for k in requested if k in state)
    evidence=tuple((k,state[k][1]) for k in requested if k in state)
    missing=tuple(k for k in requested if k not in state)
    return FactContract(expected,evidence,missing)


def fact_context_addendum(contract: FactContract | None) -> str:
    if contract is None:return ''
    rows=['\nUSER-STATED CONVERSATION FACTS (latest explicit statements; do not infer):']
    rows += [f'- {LABELS[k]}: {v} (user turn {dict(contract.evidence_turns)[k]})'
             for k,v in contract.expected]
    rows += [f'- {LABELS[k]}: NOT_VERIFIED_IN_USER_MESSAGES' for k in contract.missing]
    return '\n'.join(rows)


def _fix57d_exact_compact_pair(contract: FactContract, answer: str) -> bool:
    """Narrow short-answer grammar: '<responsable> et|, <RECENT-code>'.

    This is not general semantic verification. Every byte of the two literals
    is compared to the user-authored fact contract, with only ASCII-case
    relaxation. Do not relax this to mere substring presence.
    """
    expected = dict(contract.expected)
    if len(contract.expected) != 2 or set(expected) != {'responsable', 'code_recent'}:
        return False
    person = expected['responsable']
    code = expected['code_recent']
    if not re.fullmatch(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ '’-]{0,63}", person):
        return False
    if not re.fullmatch(r'RECENT-[A-Z0-9-]+', code, re.IGNORECASE):
        return False
    if len(answer) > 160 or '\n' in answer or '\r' in answer:
        return False
    grammar = (r'[ \t]*' + re.escape(person)
               + r'(?:[ \t]+et[ \t]+|,[ \t]*)' + re.escape(code)
               + r'[ \t]*[.!]?[ \t]*')
    return re.fullmatch(grammar, answer, re.IGNORECASE) is not None


def verify_fact_answer(contract: FactContract, output: str) -> tuple[bool, str]:
    """Fail closed for every requested, provably known field."""
    if contract.missing:return False,'requested_fact_not_proven'
    answer = str(output or '')
    folded = _fold(answer)
    if not answer.strip():return False,'empty_fact_answer'
    if _fix57d_exact_compact_pair(contract, answer):
        return True, 'all_requested_facts_verified_compact_pair'
    observed_claims = _claims(answer)
    for field, value in contract.expected:
        # Require each requested fact to be asserted as a field-value pair; mere
        # mention of the right word or code is not evidence of answering.
        if field not in observed_claims or _fold(observed_claims[field]) != _fold(value):
            return False, f'unattributed_or_wrong_{field}'
        # Literal value with lexical boundaries; substrings cannot prove a fact.
        if not re.search(r'(?<![\w-])'+re.escape(_fold(value))+r'(?![\w-])',folded):
            return False,f'missing_or_wrong_{field}'
        if field.startswith('code_'):
            prefix = 'ARCH-' if field=='code_initial' else 'RECENT-'
            values = re.findall(r'\b'+prefix+r'[A-Z0-9-]+\b',answer,re.I)
            if any(x.casefold()!=value.casefold() for x in values):
                return False,f'conflicting_{field}'
        # Denial directly around the requested fact does not attest it.
        if re.search(r'\b(?:pas\s+de|aucun[e]?|n.est\s+pas|inexistant[e]?)\b'
                     r'[^.!?\n]{0,75}(?:'+re.escape(_fold(value))+r')', folded):
            return False,f'denied_{field}'
    return True,'all_requested_facts_verified'
