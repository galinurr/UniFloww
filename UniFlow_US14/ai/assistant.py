"""US7 AI assistant: answers questions about university procedures from the
prepared knowledge base (FAQ entries).

    answer(question, entries, previous=None) -> {
        "status":  "answered" | "no_answer" | "off_topic",
        "answer":  str,            # text shown in the chat
        "sources": [faq codes],    # entries the answer is based on
        "related": [faq codes],    # other entries that may help
        "method":  "rules" | "llm",
        "context": faq code | None # set when a follow-up was answered from `previous`
    }

`entries` are plain dicts: {code, question, answer, category, keywords,
documents, steps}. The required documents and steps of the source entries are
shown by the API under the answer, so every answer says what to bring and
what to do.

Follow-up questions (US7: "context is kept")
--------------------------------------------
`previous` = {"question": str, "code": faq code} of the last answered message
in this chat. A question is answered from that entry when
* it refers back to it ("What documents do I need for it?", "А куда это
  подавать?", "Ол үшін не керек?") and does not name a different topic, or
* it matches nothing by itself and is short ("and the deadline?").
"What about the dormitory?" names a new topic, so it starts a new one.
For a follow-up about documents or steps the rules answer lists exactly those.

* rules (default, offline): the best-matching FAQ entry (ai/search.py) is
  returned as is — nothing is generated, so nothing can be invented.
* llm (when ANTHROPIC_API_KEY is set): Claude answers in the user's language
  using ONLY the entries. The answer is accepted only if it cites existing
  entries and every number in it occurs in those entries; otherwise, or if
  the API fails, the rule-based answer is used. The LLM can rephrase and
  combine entries but can never hide an entry the rules found.

Off-topic vs. no answer: when nothing matches, a question that still uses
university vocabulary ("exam", "деканат", "семестр"...) gets "no_answer"
(ask the office), anything else gets "off_topic".
"""
import logging
import re

from . import service
from .llm import AIProviderError
from .search import normalize, search_faq, words_match

log = logging.getLogger(__name__)

STATUS_ANSWERED = "answered"
STATUS_NO_ANSWER = "no_answer"
STATUS_OFF_TOPIC = "off_topic"

MAX_QUESTION_CHARS = 500
MAX_ANSWER_CHARS = 1500
MAX_LLM_ENTRIES = 30
MAX_RELATED = 3

# Both start with the sentence required by US7 ("I don't have information about this").
OFF_TOPIC_MESSAGE = (
    "I don't have information about this. I can only help with SDU procedures and documents — for example "
    "academic leave, certificates, transcripts, the dormitory, exams or tuition."
)
NO_ANSWER_MESSAGE = (
    "I don't have information about this in the UniFlow knowledge base yet. Please contact the Registrar's "
    "Office or your Dean's Office, or try \"Find a form\" to look for the right application."
)

MAX_FOLLOWUP_WORDS = 6

# Words that point back to the previous topic (EN / RU / KZ).
REFERENCE_WORDS = frozenset("""
it its this that these those them there same
это этого этому этом этот эта эту эти этих его ее её их него нее неё них туда там тогда такое
бұл бұны осы осыған ол оны оның оған сол соны онда сонда
""".split())
FOLLOWUP_OPENERS = ("and ", "also ", "what about ", "how about ", "а ", "и ", "а если ", "ещё ", "еще ",
                    "ал ", "және ", "тағы ")
# Words that ask about an aspect of a procedure, not about a topic: a match on
# them alone does not start a new topic.
ASPECT_WORDS = (
    "submit", "bring", "attach", "step", "steps", "process", "procedure", "long", "take", "time", "deadline",
    "cost", "price", "pay", "office", "next", "then", "after", "copy", "copies", "sign",
    "подавать", "подать", "сдать", "принести", "приложить", "этап", "шаг", "порядок", "долго", "срок",
    "стоит", "оплата", "потом", "после", "копия", "подпис",
    "тапсыру", "әкелу", "қадам", "мерзім", "төлем", "кейін",
)
DOCUMENT_HINTS = ("document", "documents", "papers", "bring", "attach", "need", "required", "документ",
                  "бумаг", "нужн", "принест", "прилож", "справк", "құжат", "керек", "қажет")
STEP_HINTS = ("step", "steps", "process", "procedure", "order", "what next", "how do", "how to", "этап",
              "шаг", "порядок", "процедур", "как ", "қадам", "қалай")

# Words that show the question is about the university even when no FAQ
# entry matches it (EN / RU / KZ stems; matched like search words).
DOMAIN_HINTS = (
    "university", "student", "document", "application", "apply", "certificate", "exam", "course",
    "semester", "grade", "dean", "registrar", "faculty", "program", "tuition", "credit", "diploma",
    "lecture", "teacher", "advisor", "schedule", "library", "office", "form", "deadline", "sdu",
    "университет", "вуз", "студент", "документ", "заявление", "справка", "экзамен", "курс",
    "семестр", "оценка", "деканат", "декан", "регистратор", "факультет", "специальность", "оплата",
    "кредит", "диплом", "лекция", "преподаватель", "эдвайзер", "расписание", "библиотека", "бланк",
    "срок", "сессия", "зачет",
    "құжат", "өтініш", "анықтама", "емтихан", "баға", "мамандық", "төлем", "сабақ", "оқытушы", "кесте",
    "кітапхана",
)


def _is_domain_question(question):
    words = normalize(question).split()
    return any(words_match(w, h) for w in words if len(w) > 2 for h in DOMAIN_HINTS)


def _numbers(text):
    return set(re.findall(r"\d+", text or ""))


def _result(status, answer, sources=(), related=(), method="rules", context=None):
    return {"status": status, "answer": answer, "sources": list(sources),
            "related": list(related)[:MAX_RELATED], "method": method, "context": context}


# ---------------------------------------------------------------------------
# Follow-up detection
# ---------------------------------------------------------------------------
def _words(question):
    return normalize(question).split()


def refers_back(question):
    words = _words(question)
    padded = " ".join(words) + " "
    return any(w in REFERENCE_WORDS for w in words) or padded.startswith(FOLLOWUP_OPENERS)


def _names_new_topic(match, previous_code):
    """True if the question's own best match is another entry AND it matched
    on a topic word, not only on aspect words like "submit" or "deadline"."""
    if match is None or match[0]["code"] == previous_code:
        return False
    topical = [w for w in match[1]["matched"] if not any(words_match(w, a) for a in ASPECT_WORDS)]
    return bool(topical)


def _asks_about(question, hints):
    text = " " + normalize(question) + " "
    return any((" " + h) in text for h in hints)


def followup_answer(question, entry):
    """Rule-based answer to a follow-up, from the previous entry only."""
    topic = entry["question"].rstrip("?")
    if entry.get("documents") and _asks_about(question, DOCUMENT_HINTS):
        return f"For “{topic}” you need: " + "; ".join(entry["documents"]) + "."
    if entry.get("steps") and _asks_about(question, STEP_HINTS):
        steps = " ".join(f"{i}. {s}." for i, s in enumerate(entry["steps"], 1))
        return f"Steps for “{topic}”: {steps}"
    return entry["answer"]


# ---------------------------------------------------------------------------
# Rule-based answer
# ---------------------------------------------------------------------------
def rules_answer(question, entries, matches=None):
    matches = search_faq(question, entries, limit=1 + MAX_RELATED) if matches is None else matches
    if not matches:
        if _is_domain_question(question):
            return _result(STATUS_NO_ANSWER, NO_ANSWER_MESSAGE)
        return _result(STATUS_OFF_TOPIC, OFF_TOPIC_MESSAGE)
    best = matches[0][0]
    related = [m[0]["code"] for m in matches[1:]]
    return _result(STATUS_ANSWERED, best["answer"], [best["code"]], related)


# ---------------------------------------------------------------------------
# LLM answer + validation
# ---------------------------------------------------------------------------
def validate_llm_answer(raw, entries):
    """Return (status, answer, sources) or raise AIProviderError."""
    if not isinstance(raw, dict) or not isinstance(raw.get("in_scope"), bool):
        raise AIProviderError(f"invalid assistant answer: {raw!r}")
    if not raw["in_scope"]:
        return STATUS_OFF_TOPIC, None, []
    text = raw.get("answer")
    if text is None:
        return STATUS_NO_ANSWER, None, []
    if not isinstance(text, str) or not text.strip():
        raise AIProviderError("empty answer")
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) > MAX_ANSWER_CHARS:
        raise AIProviderError("answer is too long")

    by_code = {e["code"]: e for e in entries}
    sources = raw.get("sources")
    if not isinstance(sources, list) or not sources:
        raise AIProviderError("answer cites no sources")
    sources = list(dict.fromkeys(s for s in sources if isinstance(s, str)))
    if not sources or any(s not in by_code for s in sources):
        raise AIProviderError(f"unknown sources: {raw.get('sources')!r}")

    grounded = _numbers(" ".join(
        " ".join([by_code[s]["question"], by_code[s]["answer"]] + list(by_code[s].get("documents") or [])
                 + list(by_code[s].get("steps") or []))
        for s in sources))
    if not _numbers(text) <= grounded:
        raise AIProviderError("answer contains numbers that are not in the knowledge base")
    return STATUS_ANSWERED, text, sources


def resolve_context(question, entries, previous, matches):
    """Return the previous FAQ entry if `question` is a follow-up to it, else None."""
    if not previous or not previous.get("code"):
        return None
    entry = next((e for e in entries if e["code"] == previous["code"]), None)
    if entry is None:
        return None
    best = matches[0] if matches else None
    if refers_back(question):
        return None if _names_new_topic(best, entry["code"]) else entry
    if best is None and len(_words(question)) <= MAX_FOLLOWUP_WORDS:
        return entry
    return None


def answer(question, entries, previous=None):
    question = (question or "").strip()
    if not question:
        raise ValueError("empty question")
    question = question[:MAX_QUESTION_CHARS]

    matches = search_faq(question, entries, limit=1 + MAX_RELATED)
    ctx = resolve_context(question, entries, previous, matches)
    if ctx is not None:
        related = [m[0]["code"] for m in matches if m[0]["code"] != ctx["code"]]
        fallback = _result(STATUS_ANSWERED, followup_answer(question, ctx), [ctx["code"]], related,
                           context=ctx["code"])
        # the previous entry goes first so the model sees the topic
        matches = [(ctx, None)] + [m for m in matches if m[0]["code"] != ctx["code"]]
        llm_question = f"Previous question: {previous.get('question') or ctx['question']}\nFollow-up: {question}"
    else:
        fallback = rules_answer(question, entries, matches)
        llm_question = question

    llm = service.get_llm_provider()
    if llm is None or not entries:
        return fallback

    # Give the model the best matches first, then the rest of the base.
    ordered = [m[0] for m in matches] + [e for e in entries if e not in [m[0] for m in matches]]
    context = ordered[:MAX_LLM_ENTRIES]
    try:
        status, text, sources = validate_llm_answer(llm.answer_question(llm_question, context), context)
    except AIProviderError as exc:
        log.warning("LLM assistant failed, falling back to rules: %s", exc)
        return fallback

    if status != STATUS_ANSWERED:
        if fallback["status"] == STATUS_ANSWERED:
            return fallback  # the rules found an entry: never hide it
        message = OFF_TOPIC_MESSAGE if status == STATUS_OFF_TOPIC else NO_ANSWER_MESSAGE
        return _result(status, message, method="llm")

    related = [m[0]["code"] for m in matches if m[0]["code"] not in sources]
    return _result(STATUS_ANSWERED, text, sources, related, method="llm",
                   context=ctx["code"] if ctx is not None and ctx["code"] in sources else None)
