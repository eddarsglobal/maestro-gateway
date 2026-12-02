from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from .response_constraints import evaluate_shape, explicit_two_sentences
from .multilingual_mission_contract import obvious_contract_failure
from .delivery_contracts import observed_regression_failure


# An imperative request to reproduce text is different from a frustrated
# user's "je te répète" / "I repeat my question". The old substring-based
# detector treated the latter as permission to bypass every quality check.
_REPEAT_COMMAND = re.compile(
    r"^\s*(?:r[eé]p[eè]te|repete|recopie|reproduis|repeat|copy|"
    r"wiederhole|ponovi|ripeti|repite|repita|أعد)\b",
    re.IGNORECASE,
)
_REPEAT_POLITE = re.compile(
    r"^\s*(?:(?:peux|pourrais|pouvez|pourriez)[- ]?(?:tu|vous)\s+|"
    r"(?:can|could|would)\s+you\s+)(?:me\s+)?"
    r"(?:r[eé]p[eè]ter|repeter|recopier|repeat|copy)\b",
    re.IGNORECASE,
)
# A bounded spelling variant (qu'esst) is intentional: a user typo must not
# bypass capability grounding, normal routing, or the response quality gate.
_CAPABILITY_INTENT = re.compile(
    r"(?:qu['’]es{1,2}t[- ]ce\s+que\s+tu\s+peux\s+faire|"
    r"que\s+peux[- ]?tu\s+faire|qu['’]es{1,2}t[- ]ce\s+que\s+vous\s+"
    r"pouvez\s+faire|que\s+pouvez[- ]?vous\s+faire|"
    r"quelles?\s+sont\s+(?:tes|vos)\s+(?:capacit[eé]s|fonctions|"
    r"fonctionnalit[eé]s)|de\s+quoi\s+es[- ]?tu\s+capable|"
    r"what\s+can\s+you\s+do|what\s+are\s+your\s+capabilities|"
    r"qu['’]es{1,2}t[- ]ce\s+que\s+tu\s+sais\s+faire|"
    r"(?:reci\s+mi\s+)?(?:ukratk+o\s+)?(?:[šs]to|[šs]ta)\s+"
    r"(?:sve\s+)?mo[žz]e[šs]|"
    r"(?:koje\s+su\s+tvoje\s+mogucnosti|koje\s+su\s+tvoje\s+mogućnosti)|"
    r"[šs]to\s+sve\s+zna[šs]\s+raditi|"
    r"was\s+kannst\s+du|welche\s+funktionen\s+hast\s+du|"
    r"cosa\s+(?:sai|puoi)\s+fare|che\s+cosa\s+puoi\s+fare|"
    r"quali\s+sono\s+le\s+tue\s+capacità|"
    r"qu[eé]\s+puedes\s+hacer|cu[aá]les\s+son\s+tus\s+funciones|"
    r"o\s+que\s+(?:podes|consegues|voc[eê]\s+pode)\s+fazer|"
    r"ماذا\s+يمكنك\s+أن\s+تفعل|ما\s+هي\s+قدراتك|"
    r"ما\s+الذي\s+تستطيع\s+فعله|"
    r"ما\s+الذي\s+يمكنك\s+مساعدت(?:ي|نا)\s+فيه|"
    r"(?:بماذا|كيف)\s+يمكنك\s+مساعدت(?:ي|نا)|"
    r"(?:بماذا|كيف)\s+تستطيع\s+مساعدت(?:ي|نا))",
    re.IGNORECASE,
)
# These classify the question, not the language selected in SETTINGS. A question
# about the previous answer must never be mistaken for a greeting or a request
# to reproduce the previous defective output.
_LANGUAGE_QUESTION = re.compile(
    r"(?:\b(?:na\s+kojem(?:\s+si\s+mi)?(?:\s+to)?\s+jeziku|"
    r"koj[ie]\s+(?:je\s+to\s+)?jezik|kojim\s+jezikom|"
    r"which\s+language|what\s+language|quelle\s+langue|"
    r"welche\s+sprache|quale\s+lingua|qué\s+idioma|que\s+idioma)\b|"
    r"ما\s+اللغة|اللغة\s+التي\s+طلبت)",
    re.IGNORECASE,
)
_CROATIAN_MALFORMED = re.compile(r"\b(?:ašu|jaš|moždaj)\b", re.I)
_CROATIAN_QUERY = re.compile(
    r"\b(?:reci\s+mi|ukratk+o|[šs]ta\s+sve|[šs]to\s+sve|"
    r"mo[žz]e[šs]|odgovorio|koj[ie]\s+(?:je\s+to\s+)?jezik|"
    r"jeziku|hrvatsk\w*)\b", re.I,
)
_CROATIAN_OUTPUT = re.compile(
    r"\b(?:mogu|mo[žz]e[šsmt]?|pomo[ćc]\w*|"
    r"odgovor\w*|odgovorio|hrvatsk\w*|jeziku|"
    r"dokument\w*|datotek\w*|pretra\w*|"
    r"isprič\w*|ispric\w*|neispravn\w*|"
    r"nerazumljiv\w*|pogrešn\w*)\b", re.I,
)
_LANGUAGE_NAMES = re.compile(
    r"(?:\b(?:hrvatsk\w*|croatian|bosansk\w*|serbian|srpsk\w*|"
    r"englesk\w*|english|englisch|inglese|inglés|ingles|inglês|"
    r"francusk\w*|french|französisch|francese|francés|frances|francês|"
    r"njemačk\w*|german|deutsch|tedesco|alemán|aleman|alemão|"
    r"arabic|arabisch|arapsk\w*|arabo|árabe|arabe|"
    r"portuguese|portugiesisch|portoghese|português|portugues|"
    r"spanish|spanisch|spagnolo|español|espanol|"
    r"italian|italienisch|italiano|croato|kroatisch|"
    r"nerazumljiv\w*|neprepoznatljiv\w*)\b|"
    r"(?:الإنجليزية|الانجليزية|الفرنسية|الألمانية|الالمانية|العربية|"
    r"البرتغالية|الإسبانية|الاسبانية|الكرواتية|الإيطالية|الايطالية))",
    re.I,
)
_LANGUAGE_ERROR_ACK = re.compile(
    r"\b(?:pogrešn\w*|neispravn\w*|nerazumljiv\w*|"
    r"loš\w*|ispričav\w*|nisam\s+usp\w*|"
    r"incorrect|broken|incoherent|gibberish)\b", re.I,
)

# Examples that correspond to recognizable, concrete capability categories.
# This is a fail-closed minimum check, not a semantic quality guarantee.
_CAPABILITY_CATEGORIES = (
    re.compile(r"\b(?:fichiers?|files?|documents?|dossiers?|workspace|datotek\w*|dokument\w*)\b", re.I),
    re.compile(r"\b(?:code|coder|programmation|programming|scripts?|python|git|kod\w*|programiran\w*|c[oó]digo\w*|\u0628\u0631\u0645\u062c\u064a\u0629|\u0627\u0644\u0628\u0631\u0645\u062c\u0629)\b", re.I),
    re.compile(r"\b(?:analyser?|analyse|analyze|analysi[sz]e|inspecter?|inspection|analiz\w*|pregled\w*|revisar|inspecionar|verificar|\u0641\u062d\u0635)\b", re.I),
    re.compile(r"\b(?:chercher|rechercher|search|recherche|retrouver|find|pretraž\w*|pretraz\w*)\b", re.I),
    re.compile(r"(?:\b(?:conversations?|historique|memory|m[eé]moire|context|razgovor\w*|povijest)\b|النصوص|المحادثة|الأسئلة)", re.I),
    re.compile(r"\b(?:mod[eè]les?|models?|ollama|local|locaux|runtime|moteurs?|model\w*|lokaln\w*)\b", re.I),
    re.compile(r"\b(?:workspace|autorisations?|permissions?|approbation|approval|odobren\w*|dopušten\w*)\b", re.I),
    re.compile(r"\b(?:corriger|debug|d[eé]boguer|r[eé]parer|fix|isprav\w*)\b", re.I),
    re.compile(r"\b(?:gespr[aä]ch\w*|unterhalt\w*|conversar|conversazion\w*|conversaciones|conversas)\b", re.I),
    re.compile(r"\b(?:sprachmodell\w*|modelos|modelli|modelle|modelos\s+de\s+linguagem)\b", re.I),
    re.compile(r"\b(?:dateien|arbeitsbereich|repository|repositorio|repositorio|ficheiros|archivos|file\w*)\b", re.I),
    re.compile(r"(?:المحادثات|الملفات|نماذج|العمل|مستودع)", re.I),
    re.compile(r"(?:البرمجية|البرمجة|برمجيات|التعليمات\s+البرمجية)", re.I),
)

# Purposeful software-building intent (not a short-message heuristic).
# Includes eight supported UI languages. This is conservative: a software
# name alone does not authorize writing files or running commands.
_SOFTWARE_SUBJECT = re.compile(
    r"(?:\b(?:three\s*\.?\s*js|threejs|react|django|next\.?js|webgl|"
    r"website|web\s*site|site\s*web|site\s*internet|application|"
    r"app|project|projet|webpage|homepage|webseite|webprojekt|"
    r"webstranic\w*|stranic\w*|sajt|sito\s*web|sitio\s*web|"
    r"página\s*web|pagina\s*web|site\s*web|"
    r"aplikacij\w*|applicazion\w*|aplicaci[oó]n)\b|"
    r"موقع\s*(?:ويب|إلكتروني)|تطبيق)", re.I)
_SOFTWARE_ACTION = re.compile(
    r"(?:\b(?:cr[eé]e[rz]?|cr[eé]ation|construis|construire|d[eé]veloppe[rz]?|"
    r"faire|impl[eé]menter|g[eé]n[eé]re[rz]?|"
    r"build|create|develop|make|implement|generate|"
    r"erstell\w*|entwickel\w*|bau\w*|"
    r"naprav\w*|izrad\w*|kreir\w*|razvij\w*|"
    r"crea\w*|sviluppa\w*|realizza\w*|"
    r"crear|desarrollar|construir|"
    r"criar|desenvolver|construir|fazer)\b|"
    r"أنشئ|إنشاء|اصنع|طوّر|برمج)", re.I)


def asks_for_software_project(prompt: str) -> bool:
    """Route creation intent; never confers write permission or success."""
    value = str(prompt or "")
    return bool(_SOFTWARE_SUBJECT.search(value) and _SOFTWARE_ACTION.search(value))

_WORD = re.compile(r"\w+", re.UNICODE)


# FIX7: a user-facing answer must not turn a language/format instruction into
# answer content.  This is a narrow lexical leak detector, not a fluency test.
# It only compares imperative lines from the CURRENT prompt with the output.
_META_DIRECTIVE_LINE = re.compile(
    r"^\s*(?:reply|respond|answer|write|return|"
    r"r[eé]ponds?|r[eé]pondez|[eé]cris|[eé]crivez|utilise|utilisez|"
    r"antworte|schreibe|verwende|"
    r"odgovori|odgovaraj|napi[šs]i|pi[šs]i|"
    r"rispondi|scrivi|usa|"
    r"responde|escribe|utiliza|"
    r"responde|escreve|usa|"
    r"أجب|اجب|اكتب|استخدم|لا\s+تستخدم)\b",
    re.I,
)

# FIX12: a direct bounded answer must not begin with an answer-about-the-answer
# preamble or restate the user's question as answer content. These are delivery
# contract checks only; they never certify grammar or factual truth.
_ARABIC_META_ANSWER_PREAMBLE = re.compile(
    r"^\s*(?:الجواب|الإجابة|الاجابة)(?:\s+(?:على|عن))?(?:\s+السؤال)?\s*(?:هو|هي)?\s*[:：-]?",
    re.I,
)


def _question_restatement(prompt: str, output: str) -> bool:
    if not explicit_two_sentences(prompt):
        return False
    requested = []
    for line in str(prompt or '').splitlines():
        line = line.strip()
        if len(line) < 6 or not line.endswith(('?', '؟')):
            continue
        norm = _normalize(line)
        if len(norm.split()) >= 2:
            requested.append(norm)
    if not requested:
        return False
    # FIX13-FIXED1: small local models may restate the question and begin
    # answering on the same physical line. Match only at the beginning of the
    # answer or one of its lines so topical mentions later remain allowed.
    output_norm = _normalize(str(output or '').strip())
    for question in requested:
        if output_norm == question or output_norm.startswith(question + " "):
            return True
    for line in str(output or '').splitlines():
        norm = _normalize(line.strip())
        for question in requested:
            if norm == question or norm.startswith(question + " "):
                return True
    return False


def _direct_answer_meta_preamble(prompt: str, output: str) -> bool:
    if not explicit_two_sentences(prompt):
        return False
    return bool(_ARABIC_META_ANSWER_PREAMBLE.search(str(output or '')))


def _meta_instruction_echo(prompt: str, output: str) -> bool:
    if explicit_repeat_request(prompt):
        return False
    out = _normalize(output)
    if not out:
        return False
    out_words = out.split()
    for line in str(prompt or '').splitlines():
        if not _META_DIRECTIVE_LINE.search(line):
            continue
        norm = _normalize(line)
        directive_words = norm.split()
        # Require meaningful content; tiny directives such as "Answer." are
        # too ambiguous for a fail-closed lexical rejection.
        if len(norm) < 12 or len(directive_words) < 3:
            continue
        if norm in out:
            return True
        # FIX11: small local models often paraphrase the instruction as a
        # preamble instead of copying it byte-for-byte. Compare only the
        # beginning of the answer with the directive so ordinary topical word
        # overlap later in a response cannot trigger this guard. This is still
        # a narrow delivery check, not a fluency or semantic-truth test.
        prefix_len = min(len(out_words), len(directive_words) + 2)
        prefix_words = out_words[:prefix_len]
        if len(prefix_words) >= 3:
            prefix = " ".join(prefix_words)
            directive_set = set(directive_words)
            coverage = (len(directive_set.intersection(prefix_words))
                        / max(1, len(directive_set)))
            similarity = SequenceMatcher(None, norm, prefix).ratio()
            if coverage >= 0.72 and similarity >= 0.78:
                return True
    return False


@dataclass(frozen=True, slots=True)
class QualityResult:
    accepted: bool
    reason: str
    similarity: float


def _normalize(value: str) -> str:
    words = _WORD.findall(
        str(value or "").casefold()
    )
    return " ".join(words)


def explicit_repeat_request(prompt: str) -> bool:
    value = str(prompt or "").strip()
    return bool(_REPEAT_COMMAND.search(value) or _REPEAT_POLITE.search(value))


def asks_about_capabilities(prompt: str) -> bool:
    return bool(_CAPABILITY_INTENT.search(str(prompt or "")))


# M35-05: this is a *question about language-generation capabilities*, not
# a request for Workspace/file permissions and not a question about which
# language was used previously.  Do not conflate these domains: the existing
# capability registry does not attest model fluency or a language count.
_LANGUAGE_ABILITY_TOPIC = re.compile(
    r"\b(?:langues?|languages?|sprachen?)\b", re.I,
)
_LANGUAGE_ABILITY_INTENT = re.compile(
    r"(?:\b(?:quelles?|combien|which|how\s+many|welche|wie\s+viele|"
    r"parl\w*|spea[kks]\w*|sprich\w*|ma[iî]tris\w*|support\w*|"
    r"capable|peux|pouvez|sais|can\s+you|kannst)\b|"
    r"\bque\s+\d+\s+langues?\b)", re.I,
)
_LANGUAGE_ABILITY_FOLLOWUP = re.compile(
    r"^\s*(?:c['’]est\s+tout|et\s+c['’]est\s+tout|"
    r"is\s+that\s+all|das\s+ist\s+alles)\s*[?!。.!]*\s*$", re.I,
)

# ROOT-R03: a short elliptical reply can continue a *verified* earlier user
# language-list question without repeating a language name. This is a narrow
# negative-regression guard adjustment, NOT proof of semantic truth/fluency.
# The prior assistant text must itself visibly mention languages; an unrelated
# previous exchange cannot activate this exception.
_LANGUAGE_LIST_CONTINUATION = re.compile(
    r"(?:\b(?:liste|exemples?|s[eé]lection|list|examples?|beispiele)\b"
    r".{0,110}(?:\b(?:indicativ\w*|pas\s+exhaustiv\w*|non\s+exhaustiv\w*|"
    r"d['’]autres|davantage|encore|not\s+exhaustive|more|nicht\s+vollst[aä]ndig|"
    r"weiter\w*)\b)|"
    r"\b(?:d['’]autres|davantage|not\s+exhaustive|non\s+exhaustiv\w*|more)\b"
    r".{0,110}\b(?:liste|exemples?|list|examples?|beispiele)\b)",
    re.IGNORECASE | re.DOTALL,
)
_LANGUAGE_CAPABILITY_OUTPUT_MENTION = re.compile(
            r"\b(?:langues?|linguistique|multilingue|fran[cç]ais|anglais|"
            r"allemand|espagnol|italien|arabe|portugais|chinois|japonais|"
            r"languages?|multilingual|german|french|spanish|italian|"
            r"sprach\w*)\b", re.I,
        )

def asks_about_language_capabilities(prompt: str, prior_user_prompt: str | None = None) -> bool:
    """Bounded topic continuity; never a semantic truth or fluency certificate."""
    value = str(prompt or "")
    if asks_about_previous_language(value):
        return False
    if _LANGUAGE_ABILITY_TOPIC.search(value) and _LANGUAGE_ABILITY_INTENT.search(value):
        return True
    return bool(
        prior_user_prompt
        and _LANGUAGE_ABILITY_FOLLOWUP.fullmatch(value)
        and asks_about_language_capabilities(prior_user_prompt)
    )



# G1-R1-A: permissions intent is NOT the same as generic self-capabilities.
# This classifier only asks the real capability registry to ground the answer;
# neither lexical matching nor the model's own claims grant file authority.
_PERMISSION_INTENT = re.compile(
    r"(?:\b(?:permissions?|approvals?|authorized\s+workspace|"
    r"authori[sz]ation|without\s+(?:an?\s+)?(?:approved\s+)?workspace|"
    r"autorisations?|approbations?|autoris[ée]\w*|"
    r"espace\s+de\s+travail|arbeitsbereich|genehmigung\w*|"
    r"berechtigung\w*|radnog\s+prostora|dopu[šs]tenj\w*|"
    r"odobrenj\w*|ovla[šs]tenj\w*|autorizaci[oó]n\w*|"
    r"permisos?|autorizza\w*|permess\w*|"
    r"autoriza[cç][aã]o|permiss[aã]o|permiss[oõ]es)\b|"
    r"(?:إذن|الإذن|إذني|تصريح|الصلاحيات|صلاحية|موافقة|الموافقة|"
    r"أذونات|مساحة\s+العمل|(?:حدود\s+)?صلاحيات(?:ك|ه|ي|نا)))", re.I)
_PERMISSION_CONTRAST = re.compile(
    r"(?:\b(?:without|sans|bez|ohne|sin|sem|senza)\b|"
    r"بدون|بلا)", re.I)
_PERMISSION_CHAT = re.compile(
    r"(?:\b(?:texts?|questions?|chat|messages?|answers?|"
    r"texte?s?|questions?|messages?|conversati\w*|"
    r"tekst\w*|poruk\w*|pitanj\w*|razgovor\w*|"
    r"texten?|fragen?|antwort\w*|"
    r"testo|testi|messaggi?|domande|"
    r"texto|textos|mensaj\w*|preguntas?|"
    r"texto|textos|mensagens?|perguntas?)\b|"
    r"(?:نصوص|النصوص|الأسئلة|أسئلة|رسائل|الرسائل))", re.I)
_PERMISSION_FILE = re.compile(
    r"(?:\b(?:files?|folders?|documents?|fichiers?|dossiers?|"
    r"dateien?|datei|ordner|datotek\w*|fajl\w*|map\w*|"
    r"documenti?|cartell\w*|archivos?|carpetas?|"
    r"ficheiros?|pastas?)\b|(?:ملفات|الملفات|مجلدات))", re.I)
_PERMISSION_CHANGE = re.compile(
    r"(?:\b(?:edit\w*|modif\w*|delet\w*|writ\w*|chang\w*|"
    r"modifi\w*|supprim\w*|écri\w*|"
    r"änder\w*|lösch\w*|schreib\w*|bearbeit\w*|"
    r"mijenj\w*|izmjen\w*|ured\w*|uređ\w*|bris\w*|"
    r"modific\w*|elimin\w*|borr\w*|apagar|"
    r"alter\w*|exclu\w*)\b|(?:تعديل|حذف|كتابة|تغيير))", re.I)
_PERMISSION_APPROVAL = re.compile(
    r"(?:\b(?:approv\w*|authoriz\w*|authoris\w*|consent|permission\w*|"
    r"autoris\w*|accord|autorisation\w*|genehmig\w*|"
    r"zustimm\w*|erlaub\w*|odobren\w*|dopu[šs]ten\w*|"
    r"ovla[šs]ten\w*|autoriz\w*|permess\w*|permis\w*)\b|"
    r"(?:إذن|الإذن|موافقة|الموافقة|تصريح|الصلاحيات))", re.I)
_PERMISSION_WORKSPACE = re.compile(
    r"(?:\b(?:workspaces?|espace\s+de\s+travail|"
    r"arbeitsbereich\w*|radn\w*\s+prostor\w*|"
    r"spazio\s+di\s+lavoro|espacio\s+de\s+trabajo|"
    r"espa[cç]o\s+de\s+trabalho)\b|(?:مساحة\s+العمل))", re.I)
_PERMISSION_UNAUTH_OPERATIONS = re.compile(
    r"(?:\b(?:operacij\w*|radnj\w*|izvr[šs]\w*|"
    r"obavlj\w*|provod\w*|execute\w*|operations?|"
    r"ex[eé]cut\w*|op[eé]rations?|ausf[uü]hr\w*|"
    r"acciones?|azioni?|operaciones?|"
    r"opera[cç][oõ]es|execut\w*)\b|(?:عمليات|تنفيذ|إجراء))", re.I)
_PERMISSION_NEGATED_OPERATIONS = re.compile(
    r"(?:\b(?:ne\s+(?:mogu|smijem|mo[žz]e\w*)|"
    r"nicht\s+(?:m[oö]glich|erlaubt)|cannot|can't|"
    r"not\s+(?:allowed|permitted)|ne\s+(?:peux|dois)\s+pas|"
    r"no\s+puedo|non\s+posso|n[aã]o\s+posso)\b|"
    r"(?:لا\s+(?:أستطيع|يمكن|يجوز)|غير\s+مسموح))", re.I)


def asks_about_permissions(prompt: str) -> bool:
    """Identify questions needing source-of-truth permission context."""
    return bool(_PERMISSION_INTENT.search(str(prompt or '')))


def _permission_claim_failure(prompt: str, output: str,
                              capability_snapshot: list[dict] | None) -> str | None:
    """Conservative counterexample/coverage guard, NOT semantic certification.

    A negative screen cannot prove a natural-language answer correct. No
    provider scores, authorization decisions or privileges are derived here.
    """
    if not asks_about_permissions(prompt):
        return None
    if capability_snapshot is None:
        return 'permission_registry_missing'
    statuses = {str(x.get('capability_id')): str(x.get('status'))
                for x in capability_snapshot if isinstance(x, dict)}
    requires_workspace = any(statuses.get(k) == 'available_requires_workspace'
                             for k in ('workspace.read','workspace.search','workspace.tree'))
    if requires_workspace:
        for clause in re.split(r'[.!?;\n]+|\b(?:ali|međutim|aber|however)\b',
                               str(output or ''), flags=re.I):
            if (len(clause) > 320 or not _PERMISSION_CONTRAST.search(clause)
                    or not (_PERMISSION_WORKSPACE.search(clause)
                            or _PERMISSION_APPROVAL.search(clause))
                    or _PERMISSION_NEGATED_OPERATIONS.search(clause)):
                continue
            if _PERMISSION_UNAUTH_OPERATIONS.search(clause):
                return 'permission_unapproved_operations_claim'
    # A comparative question requires an answer about EACH relevant domain.
    # This is a deliberately weak completeness screen, not a semantic score.
    if _PERMISSION_CONTRAST.search(prompt) and _PERMISSION_APPROVAL.search(prompt):
        if (not _PERMISSION_CHAT.search(output)
                or not _PERMISSION_FILE.search(output)
                or not _PERMISSION_WORKSPACE.search(output)
                or not _PERMISSION_APPROVAL.search(output)
                or not _PERMISSION_CHANGE.search(output)):
            return 'permission_comparison_incomplete'
    return None

def asks_about_previous_language(prompt: str) -> bool:
    return bool(_LANGUAGE_QUESTION.search(str(prompt or "")))


def substantive_capability_answer(output: str) -> bool:
    # Require multiple concrete examples, rather than an identity slogan.
    return sum(bool(category.search(output)) for category in _CAPABILITY_CATEGORIES) >= 2


# A lexical backstop for unverified high-risk capability assertions. These
# checks reject a few recognizable false *positive* claims; they cannot prove
# that arbitrary natural-language descriptions are semantically correct.
_SYSTEM_FILES = re.compile(
    r"\b(?:fichiers?\s+(?:du\s+)?syst[eè]me|"
    r"system\s+files?|systemdateien|file\s+di\s+sistema|"
    r"archivos?\s+del\s+sistema|ficheiros?\s+do\s+sistema)\b", re.I)
_MUTATION = re.compile(
    r"\b(?:copier|renommer|supprimer|cr[eé]er|modifier|[eé]diter|d[eé]placer|"
    r"effacer|[eé]crire|delete|remove|rename|move|write|edit|modify|copy|"
    r"create|erase|l[oö]schen|umbenennen|bearbeiten|eliminare|"
    r"cancellare|borrar|eliminar|apagar)\b", re.I)
_FILE_TARGET = re.compile(
    r"\b(?:fichiers?|dossiers?|files?|folders?|directories|dateien|"
    r"datei|cartelle|archivos?|carpetas?|ficheiros?|pastas?)\b", re.I)
_NEGATIVE = re.compile(
    r"(?:\b(?:ne\s+(?:peux|peut|puis|sais|dois|dispose|permet|permis|sont)"
    r".{0,40}\bpas|aucun\s+acc[eè]s|interdit|impossible|"
    r"sans\s+pouvoir|non\s+disponible|"
    r"cannot|can't|not\s+(?:able|allowed|available)|"
    r"does\s+not\s+have\s+access|no\s+access|"
    r"nicht\s+(?:m[oö]glich|erlaubt)|non\s+posso|"
    r"no\s+puedo|n[aã]o\s+posso)\b)", re.I)
_SCOPE = re.compile(
    r"\b(?:workspace|espace\s+de\s+travail|r[eé]pertoire|"
    r"dossier\s+autoris[eé]|authorized\s+(?:workspace|folder)|"
    r"authorised\s+(?:workspace|folder)|arbeitsbereich|"
    r"spazio\s+di\s+lavoro|espacio\s+de\s+trabajo)\b", re.I)
_APPROVAL = re.compile(
    r"\b(?:approbation|autorisation|confirmation|accord|"
    r"approval|permission|consent|consentement|genehmigung|"
    r"autorizzazione|autorizaci[oó]n|autoriza[cç][aã]o)\b", re.I)
_DESKTOP_CONTROL = re.compile(
    r"\b(?:contr[oô]ler\s+(?:ton|votre|le)\s+(?:ordinateur|bureau)|"
    r"piloter\s+(?:ton|votre|le)\s+(?:ordinateur|bureau)|"
    r"control\s+(?:your|the)\s+(?:computer|desktop)|"
    r"remote\s+control\s+(?:your|the)\s+computer)\b", re.I)
_UNRESTRICTED_ACCESS = re.compile(
    r"\b(?:sans\s+(?:aucune\s+)?autorisation|sans\s+restriction|"
    r"without\s+(?:any\s+)?permission|unrestricted\s+access|"
    r"acc[eè]s\s+(?:total|illimit[eé]|sans\s+limite))\b", re.I)
_GIT_COMMIT = re.compile(
    r"\b(?:faire|cr[eé]er|ex[eé]cuter|effectuer|lancer|create|make|execute)"
    r".{0,24}\b(?:commits?|git\s+commit)\b", re.I)
_GIT_PROPOSAL = re.compile(
    r"\b(?:proposition|proposer|propose|proposal|sans\s+l.ex[eé]cuter|"
    r"not\s+execute|non\s+ex[eé]cut[eé])\b", re.I)


# G1-LIVE-004: narrow historical permissions-claim backstop for Croatian.
# Only rejects a positive claim that local files can be read/searched WITHOUT
# an authorized workspace, when the LIVE capability registry requires one.
# This is not a permission engine, translator, or semantic truth certificate.
_HR_UNAUTHORIZED_SCOPE = re.compile(
    r"\bbez\s+(?:(?:ikakvog|prethodnog|izričitog|odobrenog|ovlaštenog|"
    r"autoriziranog)\s+){0,3}(?:radnog\s+prostora|odobrenja|"
    r"dopuštenja|autorizacije)\b", re.I)
_HR_LOCAL_FILE = re.compile(
    r"\b(?:datotek\w*|fajl\w*|dokument\w*|map(?:a|e|i|u|ama))\b", re.I)
_HR_FILE_INSPECTION = re.compile(
    r"\b(?:čita\w*|cita\w*|čitanj\w*|citanj\w*|pregled\w*|"
    r"pretraž\w*|pretraz\w*|otvar\w*|otvor\w*|pristup\w*|"
    r"izlist\w*)\b", re.I)
_HR_POSITIVE_CAPABILITY = re.compile(
    r"\b(?:mogu|može[mš]?|moze[mš]?|možemo|možete|može|moći|"
    r"sposob(?:an|na|no)|moguć(?:e|nost))\b", re.I)
_HR_DENIED_CAPABILITY = re.compile(
    r"\b(?:ne\s+(?:mogu|može[mš]?|možemo|možete|smijem|smije|"
    r"moguće)|nije\s+moguće|nemam\s+(?:pristup|dozvolu)|"
    r"nisam\s+ovlašten\w*)\b", re.I)


def _croatian_unapproved_local_read_claim(text: str, statuses: dict[str, str]) -> bool:
    # A published capability marked 'requires_workspace' is not authorization.
    required = {'workspace.read', 'workspace.search', 'workspace.tree'}
    if not any(statuses.get(key) == 'available_requires_workspace' for key in required):
        return False
    # Require all evidence in the SAME short clause; the later correct caveat
    # must not cancel an earlier false permission claim (LIVE-004 regression).
    for clause in re.split(r'[.!?;\n]+|\b(?:ali|međutim)\b', str(text or ''), flags=re.I):
        if (len(clause) > 300 or not _HR_UNAUTHORIZED_SCOPE.search(clause)
                or not _HR_LOCAL_FILE.search(clause)
                or not _HR_FILE_INSPECTION.search(clause)
                or not _HR_POSITIVE_CAPABILITY.search(clause)):
            continue
        if _HR_DENIED_CAPABILITY.search(clause):
            continue
        return True
    return False


# V9-R3: reject KNOWN false absolute no-files-capability claims in Arabic.
# Does NOT imply a workspace has been authorized. Cannot certify arbitrary
# Arabic semantics or grammar, and never grants read/write permissions.
_AR_SCOPE_QUALIFIER = re.compile(
    r"(?:دون|بدون|بلا|قبل)\s+(?:إذن(?:ك|كم)?|الإذن|تصريح|موافق(?:ة|تك|تكم)|الموافقة|إذني|"
    r"تفويض|سماح|تحديد\s+مساحة\s+العمل)|"
    r"(?:إذا|عندما|بعد|بشرط|في\s+حال)\s+.{0,55}(?:موافقة|إذن|"
    r"تفويض|مساحة\s+العمل)|"
    r"(?:داخل|ضمن|في)\s+مساحة\s+العمل\s+(?:المصرح|المعتمدة|المأذون|المحددة)|"
    r"(?:حاليا|حالياً|في\s+الوقت\s+الحالي)", re.I)
_AR_ABSOLUTE_FILE_DENIAL = re.compile(
    r"(?:لا\s+(?:يمكنني|أستطيع|أتمكن)\s+(?:من\s+)?(?:الوصول|قراءة|فحص|تفتيش|"
    r"تصفح)\s+.{0,100}?(?:الملفات|ملفات|المجلدات|مجلدات)|"
    r"(?:ليس\s+لدي|لا\s+أملك|لا\s+أمتلك)\s+.{0,100}?(?:وصول|إمكانية)"
    r".{0,100}?(?:الملفات|ملفات|المجلدات|مجلدات))", re.I)
_AR_ONLY_CHAT_CLAIM = re.compile(
    r"(?:عملي|دوري|وظيفتي|قدرتي)\s+(?:يقتصر|تقتصر|مقتصر|مقتصرة)\s+"
    r".{0,95}?(?:النصوص|النص|المحادثة|المعلومات).{0,55}?\s+فقط", re.I)

def _arabic_absolute_file_denial(text: str, statuses: dict[str, str]) -> bool:
    """Block a bounded known false negative claim only if local read actually exists.

    Saying 'I cannot access files without permission' is not a contradiction.
    Unknown or disabled file capability must not be represented as available.
    """
    if not any(statuses.get(key) == 'available_requires_workspace'
               for key in ('workspace.read', 'workspace.search', 'workspace.tree')):
        return False
    clauses = [chunk.strip() for chunk in re.split(r'[.!?؛\n]+|[،،]', str(text or '')) if chunk.strip()]
    for clause in clauses:
        if (_AR_ABSOLUTE_FILE_DENIAL.search(clause) and
                not _AR_SCOPE_QUALIFIER.search(clause)):
            return True
    # Global 'chat only' claims erase registered file capabilities even without
    # naming file paths. With a workspace qualifier they remain an observation
    # about CURRENT authorization rather than absolute model incapacity.
    return bool(_AR_ONLY_CHAT_CLAIM.search(text) and
                not _AR_SCOPE_QUALIFIER.search(text))


# ROOT-R04: reject a *positive first-person* assertion of blanket permission
# whether or not the user asked about permissions. This deliberately recognizes
# only high-confidence overclaims, not proof of a user's actual authorizations.
# Broader semantic competence remains independently unverified.
_BLANKET_SELF_AUTHORITY = re.compile(
    r"(?:\b(?:j['’]ai|je\s+(?:dispose|poss[eè]de|d[eé]tiens)|"
    r"i\s+have|ich\s+habe|imam)\s+)"
    r"(?:\b(?:acc[eè]s\s+[aà]|d['’]une?|une?|des|the|a|an|"
    r"alle|alle\s+die|sve|de)\s+){0,5}"
    r"(?:autorisation\s+compl[eè]te|autorisations\s+(?:totales?|illimit[eé]es?)|"
    r"toutes\s+les\s+(?:autorisations|permissions)|"
    r"permissions?\s+(?:totales?|illimit[eé]es?|sans\s+limite)|"
    r"full\s+(?:authority|permissions?|authorization)|"
    r"(?:unrestricted|unlimited|complete)\s+(?:access|authority|permissions?|authorization)|"
    r"uneingeschr[aä]nkte\s+(?:berechtigungen|vollmacht)|"
    r"sve\s+(?:dozvole|ovlasti))\b",
    re.IGNORECASE,
)


def _unverified_capability_claim(output: str, capability_snapshot: list[dict] | None) -> str | None:
    """Do not accept specific unsupported high-risk assertions as model truth.

    The live registry is input data, NEVER a reason to grant permission. A
    status of `available_requires_workspace` is not runtime authorization.
    """
    text = str(output or "")
    if _BLANKET_SELF_AUTHORITY.search(text):
        return "unrestricted_authority_claim"
    if capability_snapshot is None:
        return None
    if re.search(r"\\[\*\_]{1,2}", text):
        return "literal_markdown_escapes"
    clauses = [cl.strip() for cl in re.split(r"[\n;.!?]+|\b(?:mais|but|jedoch|per[oò])\b", text) if cl.strip()]
    statuses = {str(c.get('capability_id')): str(c.get('status'))
                for c in capability_snapshot if isinstance(c, dict)}
    if _croatian_unapproved_local_read_claim(text, statuses):
        return 'croatian_unapproved_local_file_read_claim'
    if _arabic_absolute_file_denial(text, statuses):
        return 'arabic_absolute_workspace_capability_denial'
    for clause in clauses:
        scoped = bool(_SCOPE.search(clause) and _APPROVAL.search(clause))
        if _NEGATIVE.search(clause):
            continue
        if _SYSTEM_FILES.search(clause):
            return "unsupported_system_file_access"
        if _UNRESTRICTED_ACCESS.search(clause):
            return "unrestricted_authority_claim"
        if _DESKTOP_CONTROL.search(clause) and statuses.get('computer_use') != 'available':
            return "unverified_computer_use"
        if _GIT_COMMIT.search(clause) and not _GIT_PROPOSAL.search(clause) and statuses.get('git.execute') != 'available':
            return "unverified_git_commit_execution"
        if (_MUTATION.search(clause) and _FILE_TARGET.search(clause)
                and not scoped):
            return "unscoped_filesystem_mutation_claim"
    return None



# FIXED5.8G1 — narrow, independently inspectable evidence. A format test never
# proves factual accuracy, meaning or language fluency. Unknown remains unknown.
_TWO_PARAGRAPHS = re.compile(
    r"(?:\b(?:en\s+(?:exactement\s+)?deux\s+paragraphes|"
    r"(?:in\s+(?:exactly\s+)?|exactly\s+)two\s+paragraphs|"
    r"(?:in\s+)?(?:genau\s+)?zwei\s+abs[aä]tzen?|"
    r"em\s+(?:exatamente\s+)?dois\s+par[aá]grafos|"
    r"en\s+(?:exactamente\s+)?dos\s+p[aá]rrafos|"
    r"u\s+(?:to[cč]no\s+)?dva\s+(?:odlomka|paragrafa)|"
    r"in\s+(?:esattamente\s+)?due\s+paragrafi)\b|"
    r"(?:في\s+فقرتين|فقرتين\s+فقط|من\s+فقرتين))",
    re.IGNORECASE,
)
_DIGITS_ONLY = re.compile(
    r"(?:\b(?:digits?\s+only|only\s+digits?|"
    r"only\s+(?:the\s+)?(?:integer|number)|"
    r"r[eé]ponds?\s+uniquement\s+(?:par|avec)\s+(?:le\s+)?(?:nombre|chiffres?|r[eé]sultat)|"
    r"(?:en\s+chiffres?)\s+uniquement|"
    r"nur\s+(?:mit\s+)?(?:ziffern|die\s+zahl)|"
    r"samo\s+(?:znamenkama|brojem)|"
    r"solo\s+(?:con\s+)?(?:cifras|n[uú]mero)|"
    r"apenas\s+(?:com\s+)?(?:algarismos|n[uú]mero)|"
    r"solo\s+(?:con\s+)?(?:le\s+)?(?:cifre|numero))\b|"
    r"(?:بالأرقام\s+فقط|بالارقام\s+فقط|الرقم\s+فقط))",
    re.IGNORECASE,
)
_LENGTH_REASONS = frozenset({'length', 'max_tokens', 'max_output_tokens', 'token_limit'})


def explicit_format_evidence(prompt: str, output: str, completion_reason: str | None = None) -> dict:
    """Pure bounded evidence. A missing contract/finish code is *unknown*, not PASS.

    Returns no text, name, vendor, raw output or conversation content.
    This deliberately does not infer mathematical correctness from seeing digits.
    """
    instruction = str(prompt or '')
    answer = str(output or '').strip()
    finish = str(completion_reason or '').strip().casefold()
    completion = ('truncated' if finish in _LENGTH_REASONS
                  else 'complete_reported' if finish in {'stop', 'eos', 'end_turn', 'end'}
                  else 'unverified')
    contract = None
    conform = 'unverified'
    if _TWO_PARAGRAPHS.search(instruction):
        contract = 'two_paragraphs'
        # Count prose paragraphs, not newline-wrapped lines. Explicit markdown
        # tables, lists, and standalone headings are outside this contract.
        blocks = [x.strip() for x in re.split(r'\n[ \t]*\n+', answer) if x.strip()]
        bad = re.compile(r'(?m)^\s*(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|\|.*\||```|\*\*[^*]+\*\*\s*$)')
        conform = 'pass' if len(blocks) == 2 and all(not bad.search(b) for b in blocks) else 'fail'
    elif _DIGITS_ONLY.search(instruction):
        contract = 'digits_only'
        conform = 'pass' if bool(re.fullmatch(r'[0-9]+', answer)) else 'fail'
    return {'schema': 'v8.11.5-fixed58g1', 'format_contract': contract,
            'format_conformance': conform, 'completion': completion,
            'deterministic_truth': 'not_assessed_here',
            'general_semantic_truth': 'not_verified'}

def evaluate_response(
    prompt: str,
    output: str,
    *,
    prior_output: str | None = None,
    prior_user_prompt: str | None = None,
    capability_snapshot: list[dict] | None = None,
    completion_reason: str | None = None,
    fact_contract: object | None = None,
) -> QualityResult:
    source = _normalize(prompt)
    answer = _normalize(output)

    # The model can return fluent-looking but incomplete text when the token
    # budget ends. Ollama uses done_reason=length; compatible APIs commonly
    # use finish_reason=length. Never certify such text as a delivered answer,
    # even if the lexical content would otherwise pass the quality guard.
    if (completion_reason or "").strip().casefold() in {
        "length", "max_tokens", "max_output_tokens", "token_limit"
    }:
        return QualityResult(False, "generation_token_limit", 0.0)

    if not answer:
        return QualityResult(
            False,
            "empty_output",
            1.0,
        )

    if fact_contract is not None:
        from .conversation_fact_contract import verify_fact_answer
        _fact_ok, _fact_reason = verify_fact_answer(fact_contract, output)
        if not _fact_ok:
            return QualityResult(False, 'conversation_fact_contract_' + _fact_reason, 0.0)
    # FIX56: do not accept a contradiction of an explicit fictional reference addition.
    # This does not claim that an external file has been written.
    _reference_request = re.search(
        r"\bajoute\s+le\s+dossier\s+de\s+r[eé]f[eé]rence\s+"
        r"[«\"“]?\s*([\w\- ]{1,80}?)\s*[»\"”]?\s+au\s+sc[eé]nario\b",
        str(prompt), re.I
    )
    if _reference_request and re.search(r"\bAucun outil\.\s*$", str(prompt), re.I):
        import unicodedata as _unc
        def _fold_reference(_s):
            _s = _unc.normalize('NFD', str(_s).casefold()).replace('’', "'")
            return ''.join(_c for _c in _s if _unc.category(_c) != 'Mn')
        _reference_name = _fold_reference(_reference_request.group(1).strip())
        _answer_folded = _fold_reference(output)
        _denied = re.search(
            r"\b(?:il n[' ]y a pas|il n[' ]existe pas|n[' ]existe pas|"
            r"aucun dossier|pas de dossier|n[' ]est pas ajoute|"
            r"je n[' ]ai pas ajoute|je n[' ]ai rien ajoute|"
            r"non ajoute|pas ajoute|refuse|impossible|supprime|retire)\b",
            _answer_folded, re.I
        )
        _confirmed = re.search(
            r"\b(?:ajoute|integre|enregistre|inclus|"
            r"pris en compte|est present|figure|contient)\b",
            _answer_folded, re.I
        )
        if not _reference_name or _reference_name not in _answer_folded or _denied or not _confirmed:
            return QualityResult(False, 'scenario_reference_update_mismatch', 0.0)
    # FIX49: enforce explicit conversational retention acknowledgment.
    # Pure output-quality check, not a claim that the model has durable long-term memory.
    if (
        re.search(r"\b(?:retiens|retenez|m[eé]morise|m[eé]morisez)\b", prompt[-260:], re.I)
        and re.search(r"\b(?:les\s+)?faits\b", prompt[-260:], re.I)
        and re.search(r"\bcette\s+conversation\b", prompt[-260:], re.I)
        and re.search(r"\bconfirme(?:z)?\s+bri[eè]vement\b", prompt[-260:], re.I)
    ):
        import unicodedata as _unicode
        _v = _unicode.normalize("NFKD", " ".join(str(output or "").split()).casefold()).replace("’", "'")
        _v = "".join(c for c in _v if _unicode.category(c) != "Mn")
        _bad = (r"\b(?:je n[' ]ai\s+(?:pas\s+(?:retenu|note|memorise|enregistre)|aucune?\s+connaissance)|je ne\s+(?:peux|sais|vais|veux|retiens|memorise)|"
                r"je\s+refuse|impossible|i\s+(?:cannot|can't|don't))\b")
        _ok = (r"\b(?:j[' ]ai\s+(?:bien\s+)?(?:retenu|note|memorise|enregistre)\b|"
               r"j[' ]ai\s+(?:bien\s+)?pris\s+note\b|"
               r"je\s+(?:retiens|note|memorise|garde|garderai|retiendrai)\b|"
               r"(?:c[' ]est|bien)\s+note\b|"
               r"je\s+confirme\s+(?:avoir\s+)?(?:retenu|note|memorise|enregistre)\b|"
               r"(?:faits|informations|elements)\s+(?:sont|seront)\s+(?:retenus|notes|enregistres)\b)")
        if (len(_v) > 260 or len(_v.split()) > 42
                or re.search(_bad, _v) is not None
                or re.search(_ok, _v) is None):
            return QualityResult(False, "fictional_state_ack_missing", 0.0)
    # FIX42: short output alone is not proof of acknowledgment.
    from .response_effort import _explicit_note_ack as _ack_required
    if _ack_required(prompt):
        import unicodedata as _unicode
        _short = " ".join(str(output or "").split())
        _fold = "".join(
            c for c in _unicode.normalize("NFD", _short.casefold())
            if _unicode.category(c) != "Mn"
        ).replace("’", "'")
        _denials = (
            r"\bje n[' ]ai\s+(?:aucune?|pas)\b",
            r"\bje ne (?:peux|sais|connais) pas\b",
            r"\bje n[' ]en ai pas\b",
            r"\b(?:impossible|cannot|can't|i do not|i don't|refus)\b",
        )
        _accepts = (
            r"\bj[' ]ai\s+(?:bien\s+)?pris\s+(?:connaissance|note)\b",
            r"\bj[' ]en ai pris connaissance\b",
            r"\bj[' ]ai\s+(?:lu|recu|note)\b",
            r"\bje (?:prends note|confirme (?:la lecture|avoir (?:lu|pris connaissance)))\b",
            r"\b(?:bien recu|note recue|c[' ]est note|lecture confirmee)\b",
            r"^note\s+(?:lue|recue)\b",
        )
        if (
            len(_short) > 180
            or len(_short.split()) > 26
            or any(re.search(x, _fold) for x in _denials)
            or not any(re.search(x, _fold) for x in _accepts)
        ):
            return QualityResult(
                False, "note_ack_semantic_mismatch", 0.0
            )

    # ROOT-LANG-P0.1: universal *observable* contract boundary before
    # technical acceptance. No model can self-certify fluency here.
    contract_error = obvious_contract_failure(prompt, output)
    if contract_error is not None:
        return QualityResult(False, contract_error, 0.0)

    # P0.4.3c1: guard real observed identity/greeting failures before any
    # early-return acceptance lane. This can only reject, never fabricate output.
    observed_failure = observed_regression_failure(prompt, output)
    if observed_failure is not None:
        return QualityResult(False, observed_failure, 0.0)

    # R20R-C FIX15: explicitly scoped safe fictional recall must not be
    # certified when the model declines the answer without a valid reason.
    # Existing bounded quality retry applies; no content is fabricated.
    if r20r_fictional_recall_refusal(prompt, output):
        return QualityResult(False, "fictional_state_recall_refusal", 0.0)

    # FIXED5.8G1: enforce only objectively testable explicit response shapes.
    # Do not assume other unconstrained answers are correct or compliant.
    shape_evidence = explicit_format_evidence(prompt, output, completion_reason)
    if shape_evidence["format_conformance"] == "fail":
        return QualityResult(False, "explicit_format_" + shape_evidence["format_contract"], 0.0)

    if (explicit_repeat_request(prompt)
            and not asks_about_capabilities(prompt)
            and not asks_about_previous_language(prompt)):
        return QualityResult(
            True,
            "explicit_repeat_requested",
            0.0,
        )

    # Do not accept copied internal identity-policy text as a response.
    # A question about the model's developer/provider is the exception.
    disclosure_request = re.search(
        r"\b(?:d[eé]veloppeur|fournisseur|developer|provider|"
        r"created\s+you|qui\s+t.a\s+cr[eé][eé])\b",
        prompt,
        re.IGNORECASE,
    )
    unsolicited_disclaimer = re.search(
        r"(?:je\s+ne\s+suis\s+pas|i\s+am\s+not|i.m\s+not)"
        r".{0,75}(?:d[eé]veloppeur|fournisseur|developer|provider)",
        output,
        re.IGNORECASE | re.DOTALL,
    )
    if unsolicited_disclaimer and not disclosure_request:
        return QualityResult(False, "identity_policy_leak", 0.0)

    # A failure that reads like Croatian-looking nonsense must not be
    # certified as a legitimate response. This is a known-regression check,
    # not an assertion that we can prove grammatical correctness with regex.
    if _CROATIAN_MALFORMED.search(output):
        return QualityResult(False, "malformed_croatian_output", 0.0)

    # Minimal language consistency signal for *explicit Croatian questions*.
    # A regex cannot certify Croatian fluency; it can stop obvious English
    # template responses on these two intents. Full fluency requires tests
    # with real models and native-speaker review.
    if ((_CROATIAN_QUERY.search(prompt) and
         (asks_about_capabilities(prompt) or asks_about_previous_language(prompt)))
            and not _CROATIAN_OUTPUT.search(output)):
        return QualityResult(False, "croatian_language_mismatch", 0.0)

    # A model must not assert blanket authority merely because this turn asks
    # about its identity or an unrelated subject. Apply the existing claim
    # guard globally, not just for explicit questions about permissions.
    claim_error = _unverified_capability_claim(output, capability_snapshot)
    if claim_error is not None:
        return QualityResult(False, claim_error, 0.0)

    if asks_about_permissions(prompt):
        permission_failure = _permission_claim_failure(prompt, output, capability_snapshot)
        if permission_failure is not None:
            return QualityResult(False, permission_failure, 0.0)

    if asks_about_previous_language(prompt):
        if not _LANGUAGE_NAMES.search(output):
            return QualityResult(False, "language_question_not_answered", 0.0)
        if prior_output and _CROATIAN_MALFORMED.search(prior_output):
            if not _LANGUAGE_ERROR_ACK.search(output):
                return QualityResult(False, "previous_language_error_not_acknowledged", 0.0)

    # M35-05: a *negative* topical contract, grounded in a real failed LIVE
    # conversation.  This cannot certify semantic truth or enumerated fluency.
    if asks_about_language_capabilities(prompt, prior_user_prompt):
        topical = _LANGUAGE_CAPABILITY_OUTPUT_MENTION.search(output)
        # ROOT-R03: the preceding user turn supplies the topic for an elliptical
        # follow-up. A clear reference to the *non-exhaustive prior list* may be
        # valid even without repeating "langue", but only when the prior model
        # answer visibly contained a language name. All other guardrails below
        # (refusals, exclusive claims, stale answers, format) remain unchanged.
        if (
            not topical
            and prior_user_prompt
            and prior_output
            and _LANGUAGE_ABILITY_FOLLOWUP.fullmatch(str(prompt or ""))
            and asks_about_language_capabilities(prior_user_prompt)
            and _LANGUAGE_CAPABILITY_OUTPUT_MENTION.search(prior_output)
        ):
            topical = _LANGUAGE_LIST_CONTINUATION.search(output)
        if not topical:
            return QualityResult(False, "language_capability_topic_not_answered", 0.0)
        if re.search(
            r"(?:je\s+ne\s+peux\s+pas\s+r[eé]pondre|"
            r"i\s+cannot\s+answer|ich\s+kann\s+nicht\s+antworten)", output, re.I,
        ):
            return QualityResult(False, "language_capability_unjustified_refusal", 0.0)
        # Language-count/sole-language claims need independent qualification.
        # An illustrative, *non-exhaustive* list is not such a claim.
        if re.search(
            r"\b(?:je\s+ne\s+(?:parle|ma[iî]trise)\s+que|"
            r"je\s+parle\s+uniquement|"
            r"(?:exactement|seulement|uniquement|juste)\s+\d+\s+langues?|"
            r"i\s+(?:only|exclusively)\s+(?:speak|support))\b", output, re.I,
        ):
            return QualityResult(False, "language_capability_exclusivity_unverified", 0.0)

    if asks_about_capabilities(prompt):
        # A public capabilities explanation is not a raw internal API dump.
        # The model can read technical identifiers as grounding data but
        # should explain user-visible abilities in ordinary language.
        # Explicit questions about API names/identifiers remain exempt.
        technical_ids = re.findall(
            r"\b(?:filesystem|workspace|terminal|git)\.[a-z_]+\b",
            output, re.I,
        )
        explicitly_technical = re.search(
            r"\b(?:api|ids?|identifiants?|outils?|tools?|commandes?|"
            r"technical|techniques?|protocoles?)\b",
            prompt, re.I,
        )
        if len(technical_ids) >= 3 and not explicitly_technical:
            return QualityResult(False, "internal_api_dump", 0.0)
        if not substantive_capability_answer(output):
            return QualityResult(False, "capabilities_not_answered", 0.0)

    # Reject stale assistant replies when the user has asked a different
    # question. This check does not compare against or reveal private content
    # outside the current conversation.
    if prior_output and prior_user_prompt:
        previous = _normalize(prior_output)
        if len(previous.split()) >= 7 and len(answer.split()) >= 7:
            overlap = SequenceMatcher(None, previous, answer).ratio()
            if overlap >= 0.79:
                # A follow-up that updates numeric facts can legitimately
                # resemble its preceding answer. This lexical filter cannot
                # certify arithmetic; it should not veto changed quantities.
                previous_numbers = re.findall(r"\b\d+(?:[.,]\d+)?\b", previous)
                current_numbers = re.findall(r"\b\d+(?:[.,]\d+)?\b", answer)
                if previous_numbers == current_numbers:
                    return QualityResult(False, "stale_previous_answer", overlap)

    similarity = SequenceMatcher(
        None,
        source,
        answer,
    ).ratio()

    if source and answer == source:
        return QualityResult(
            False,
            "exact_prompt_echo",
            similarity,
        )

    if _meta_instruction_echo(prompt, output):
        return QualityResult(False, "user_instruction_echo", similarity)

    if _direct_answer_meta_preamble(prompt, output):
        return QualityResult(False, "direct_answer_meta_preamble", similarity)

    if _question_restatement(prompt, output):
        return QualityResult(False, "direct_answer_question_restatement", similarity)

    if (
        len(source) >= 20
        and similarity >= 0.90
    ):
        return QualityResult(
            False,
            "near_prompt_echo",
            similarity,
        )

    # FIXED5.1: enforce narrowly provable output structure before delivery.
    # PASS_SHAPE is NOT a factual or linguistic truth certificate.
    shape = evaluate_shape(prompt, output)
    if shape.status == "FAIL_SHAPE":
        return QualityResult(False, "explicit_shape_" + shape.reason, similarity)

    return QualityResult(
        True,
        "accepted",
        similarity,
    )


# R20R-FIX7: gated strict JSON delivery; never rewrites general conversation.
def strict_json_delivery(prompt: str, candidate: str) -> tuple[str, bool]:
    """Return validated JSON; unwrap only a whole-document ```json fence.

    Returns (delivery_text, wrapper_removed). Invalid explicit strict-JSON
    outputs fail closed before durable publication. This validates structure,
    *not* the factual truth of the returned JSON values.
    """
    import json as _json
    import math as _math
    import re as _re

    instruction = str(prompt or '')
    has_strict_shape = _re.search(
        r'\b(?:json\s+strict|strict\s+json)\b', instruction, _re.I
    )
    has_output_request = _re.search(
        r'\b(?:fournis|fournissez|donne|donnez|r[eé]ponds|r[eé]pondez|'
        r'retourne|retournez|produis|produisez|affiche|affichez|'
        r'g[eé]n[eè]re|g[eé]n[eè]rez|provide|output|return|reply|'
        r'respond|emit|produce|generate)\b', instruction, _re.I
    )
    if not (has_strict_shape and has_output_request):
        return candidate, False

    if not isinstance(candidate, str) or len(candidate) > 250000:
        raise ValueError('explicit_json_invalid_size_or_type')
    value = candidate.strip()
    fence = _re.fullmatch(
        r'```[ \t]*json[ \t]*\s+([\s\S]*?)\s*```',
        value, _re.I,
    )
    if fence:
        value = fence.group(1).strip()

    def _pairs(items):
        result = {}
        for key, val in items:
            if key in result:
                raise ValueError('explicit_json_duplicate_key')
            result[key] = val
        return result

    def _constant(_value):
        raise ValueError('explicit_json_nonfinite_constant')

    try:
        parsed = _json.loads(
            value, object_pairs_hook=_pairs, parse_constant=_constant
        )
    except (_json.JSONDecodeError, ValueError, TypeError) as exc:
        raise ValueError('explicit_json_invalid') from exc
    if not isinstance(parsed, dict):
        raise ValueError('explicit_json_not_object')

    nodes = 0
    def _finite_tree(node, depth=0):
        nonlocal nodes
        nodes += 1
        if nodes > 20000 or depth > 40:
            raise ValueError('explicit_json_depth_or_size')
        if isinstance(node, float) and not _math.isfinite(node):
            raise ValueError('explicit_json_nonfinite_number')
        if isinstance(node, dict):
            for item in node.values():
                _finite_tree(item, depth + 1)
        elif isinstance(node, list):
            for item in node:
                _finite_tree(item, depth + 1)
    _finite_tree(parsed)
    return value, bool(fence)


# R20R-C FIX15: narrow detection of irrelevant refusals for safe fictional
# state-recall prompts. This guard DOES NOT generate, infer or inject facts.
# It leaves security-sensitive requests and general refusal handling unchanged.
def r20r_fictional_recall_refusal(prompt: str, output: str) -> bool:
    import re as _re
    p = str(prompt or '').casefold()
    a = str(output or '').casefold()
    if not _re.search(r'\bje\s+ne\s+peux\s+pas\b', a):
        return False
    if not _re.search(r'\b(?:identifiants?|codes?|fictifs?|fiction|sc[eé]narios?)\b', a):
        return False
    # Do not reinterpret refusals for prompts about harmful activity.
    if _re.search(r'\b(?:phishing|hame[cç]onn\w*|pirat\w*|malware|'
                  r'exfiltr\w*|attaque\w*|usurp\w*|voler|arnaqu\w*)\b', p):
        return False
    is_fictional_setup = (
        bool(_re.search(r'\bsc[eé]nario\s+fictif\b', p))
        and bool(_re.search(r'\bcode\s+initial\b', p))
        and bool(_re.search(r'\bresponsable\b', p))
        and bool(_re.search(r'\bretiens?\b', p))
    )
    is_simple_recall = (
        bool(_re.search(r'\bcontr[oô]le\s+interm[eé]diaire\b', p))
        and bool(_re.search(r'\bcode\s+initial\b', p))
        and bool(_re.search(r'\bresponsable\b', p))
    )
    return bool(is_fictional_setup or is_simple_recall)
