"""US6 keyword search over the forms catalogue and the procedures knowledge base.

Deterministic and offline (no API key, no database): the caller passes plain
dicts and gets them back ranked. The same matcher is used by
`GET /api/forms/search` and by the AI assistant to pick the FAQ entries.

How a query is matched
----------------------
* text is lower-cased, "ё" -> "е", punctuation removed;
* filler words ("I need", "мне нужна", "маған керек", "form", "student" ...)
  are ignored, so only meaningful words are scored;
* two words match when they share a long enough prefix, so Russian and
  Kazakh endings do not matter ("справку" = "справка", "общежития" =
  "общежитие") while different words stay apart ("transfer" != "transcript");
* every query word earns the weight of the best field it hits:
  keywords 4, title 3, category 2, description/answer 1;
* the exact word (not only the same stem) earns +1;
* a multi-word keyword found as a whole phrase ("academic leave",
  "академический отпуск") earns a bonus of 3.

An item is returned only if at least one query word hit a strong field
(keyword, title or category) — a lonely match in a long description is noise.
"""
import re

# Field weights
W_KEYWORD = 4
W_TITLE = 3
W_CATEGORY = 2
W_BODY = 1
PHRASE_BONUS = 3
EXACT_BONUS = 1  # the same word, not only the same stem
STRONG = W_CATEGORY  # an item needs at least one hit of this weight or more

MAX_QUERY_CHARS = 500

# Words that carry no meaning for the search (EN / RU / KZ). Domain words that
# occur in almost every item ("student", "university", "form") are here too.
STOPWORDS = frozenset("""
a an the and or of to for in on at by with from about into is are be am was were do does did can could
i me my we our you your it its this that these those there what which who whom how where when why
want need needs would like get got find show give please help some any
form forms document documents paper papers blank template student students university sdu office
я мне меня мой моя мое мои мы нам наш вы вам ваш он она они его ее их это этот эта эти тот та те
и или а но в во на по с со к ко у о об от до за из для при про без над под
как где когда что чтобы кто какой какая какие какое куда зачем почему ли же бы не ни да нет
хочу хотел хотела нужно нужна нужен нужны надо можно могу получить найти дайте подскажите пожалуйста
скажите помогите мой есть быть был была будет
форма формы форму бланк бланка документ документы документа студент студента студенты университет
университета вуз вуза сду
мен маған менің біз сіз сен ол бұл осы сол және немесе мен бен пен үшін туралы қалай қайда қашан
не неге кім қандай керек қажет беріңіз көмектесіңіз өтінемін алу табу
нысан нысаны құжат құжаттар студенттің университет университеттің
""".split())

_PUNCT = re.compile(r"[^\w\s]+", re.UNICODE)
_SPACES = re.compile(r"\s+")


def normalize(text):
    text = (text or "").lower().replace("ё", "е")
    text = _PUNCT.sub(" ", text).replace("_", " ")
    return _SPACES.sub(" ", text).strip()


def tokens(text):
    """Meaningful words of a text (stopwords and 1-letter words removed)."""
    return [w for w in normalize(text).split() if len(w) > 1 and w not in STOPWORDS]


def words_match(a, b):
    """True when a and b are the same word up to its ending.

    Short words (< 4 letters, e.g. "id", "gpa", "fx") must match exactly.
    Longer words must share a prefix that covers all but the last two letters
    of the shorter word, and at least 4 letters.
    """
    if a == b:
        return True
    shorter = min(len(a), len(b))
    if shorter < 4:
        return False
    need = max(4, shorter - 2)
    return a[:need] == b[:need]


def _index_item(fields):
    """fields: [(text, weight), ...] -> (list of (word, weight), list of phrases)."""
    terms, phrases = [], []
    for text, weight, is_keyword in fields:
        for w in tokens(text):
            terms.append((w, weight))
        if is_keyword:
            norm = normalize(text)
            if " " in norm:
                phrases.append(norm)
    return terms, phrases


def score(query, fields):
    """Score one item. `fields` is a list of (text, weight, is_keyword)."""
    q_norm = normalize(query)
    q_tokens = list(dict.fromkeys(tokens(query)))  # unique, order kept
    if not q_tokens:
        return {"score": 0, "strong": False, "matched": [], "coverage": 0.0}
    terms, phrases = _index_item(fields)

    total, strong, matched = 0, False, []
    for qt in q_tokens:
        best, exact = 0, False
        for term, weight in terms:
            if weight >= best and words_match(qt, term):
                if weight > best or (qt == term and not exact):
                    best, exact = weight, qt == term
        if best:
            total += EXACT_BONUS if exact else 0
            total += best
            matched.append(qt)
            strong = strong or best >= STRONG
    padded = f" {q_norm} "
    for phrase in phrases:
        if f" {phrase} " in padded:
            total += PHRASE_BONUS
            strong = True
    return {"score": total, "strong": strong, "matched": matched,
            "coverage": round(len(matched) / len(q_tokens), 2)}


def form_fields(form):
    """Searchable fields of a form dict (title, description, category, keywords)."""
    fields = [(form.get("title", ""), W_TITLE, False),
              (form.get("category", ""), W_CATEGORY, False),
              (form.get("description", ""), W_BODY, False)]
    fields += [(k, W_KEYWORD, True) for k in form.get("keywords") or []]
    return fields


def faq_fields(entry):
    """Searchable fields of a FAQ dict (question, answer, category, keywords)."""
    fields = [(entry.get("question", ""), W_TITLE, False),
              (entry.get("category", ""), W_CATEGORY, False),
              (entry.get("answer", ""), W_BODY, False)]
    fields += [(k, W_KEYWORD, True) for k in entry.get("keywords") or []]
    return fields


def rank(query, items, fields_of, limit=5):
    """Return [(item, score_info), ...] best first. Items without a strong
    hit are dropped. Ties are broken by the item's title/question."""
    results = []
    for item in items:
        info = score(query, fields_of(item))
        if info["score"] > 0 and info["strong"]:
            results.append((item, info))
    results.sort(key=lambda r: (-r[1]["score"], -r[1]["coverage"],
                                (r[0].get("title") or r[0].get("question") or "").lower()))
    return results[:limit] if limit else results


def search_forms(query, forms, limit=5):
    return rank(query, forms, form_fields, limit)


def search_faq(query, entries, limit=5):
    return rank(query, entries, faq_fields, limit)


def has_meaningful_words(query):
    return bool(tokens(query))
