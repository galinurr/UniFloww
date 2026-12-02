"""US15 semantic search over regulations, forms and the user's own documents.

Offline and deterministic (no API key, no database, no model download): the
caller passes plain dicts ("documents" of the index) and gets them back ranked
with a relevance percentage and an excerpt. It is the engine behind
`GET /api/search`.

Why it finds things "even when I do not know the exact terminology"
---------------------------------------------------------------------
Three signals are blended into one relevance score:

1. Lexical (weight 0.40)   - the existing keyword matcher of `ai/search.py`
   (stems, field weights, phrase bonus). Exact wording scores best.
2. Concepts (weight 0.35)  - `ai/thesaurus.py` maps words of English, Russian
   and Kazakh to language-independent concepts ("postpone", "extend",
   "deadline" and "отсрочка" all mean DELAY). A query and a text that share a
   concept are related even when they share no word.
3. Character n-grams (0.25) - TF-IDF vectors of 3-5 letter pieces of words.
   They survive endings, typos and different word forms ("общежитие" ~
   "общежития", "transcripts" ~ "transcript") without a dictionary.

The index is rebuilt for every request from the items passed in, so it is
always in sync with the database (the public catalogue is a few dozen rows;
a user's own documents are split into short passages).

A `Result` is "exact" when at least one query word is found as a word (or a
stem) in a strong field, and "related" when it was found only through concepts
or n-grams - the interface shows the difference to the user.

To plug in a neural embedding model later, replace `similarity()` - everything
else (index, ranking, excerpts, API) stays the same.
"""
import math
import re
from collections import Counter

from .search import STOPWORDS, normalize, score as lexical_score, tokens, words_match
from .thesaurus import concept_label, concepts_of, related_of

# Blend of the three signals (sums to 1.0)
W_LEXICAL = 0.40
W_CONCEPT = 0.35
W_NGRAM = 0.25

MIN_EXACT = 12              # percent; an exact word hit below this is noise
MIN_RELATED = 30            # percent; a hit by meaning only must be at least this relevant
MAX_QUERY_CHARS = 500
PASSAGE_CHARS = 320         # size of one passage of a long document
PASSAGE_OVERLAP = 60
MAX_DOC_CHARS = 60_000      # a document's text is indexed up to this length
EXCERPT_CHARS = 260

NGRAM_SIZES = (3, 4, 5)


# ---------------------------------------------------------------------------
# Vector helpers
# ---------------------------------------------------------------------------
def char_ngrams(word):
    """3-5 letter pieces of one word, padded so word edges count."""
    padded = f"^{word}$"
    grams = []
    for n in NGRAM_SIZES:
        if len(padded) < n:
            continue
        grams.extend(padded[i:i + n] for i in range(len(padded) - n + 1))
    return grams


def ngram_counts(text):
    counts = Counter()
    for word in tokens(text):
        if len(word) >= 3:
            counts.update(char_ngrams(word))
    return counts


def concept_counts(text, expand=False):
    """Concept occurrences of a text. With expand=True (queries only) the related
    concepts of each hit are added with their lower weights."""
    counts = Counter()
    for word in tokens(text):
        for cid in concepts_of(word):
            counts[cid] += 1
    if expand:
        for cid, count in list(counts.items()):
            for other, weight in related_of(cid).items():
                counts[other] += count * weight
    return counts


def _idf(documents_counts):
    """Smoothed inverse document frequency over a list of Counters."""
    n = len(documents_counts)
    df = Counter()
    for counts in documents_counts:
        df.update(counts.keys())
    return {term: math.log((1 + n) / (1 + d)) + 1.0 for term, d in df.items()}, n


def _weigh(counts, idf, default_idf):
    # counts below 1 are the lower weights of related concepts: keep them as they are
    return {t: ((1 + math.log(c)) if c >= 1 else c) * idf.get(t, default_idf) for t, c in counts.items()}


def _cosine(a, b):
    if not a or not b:
        return 0.0
    if len(b) < len(a):
        a, b = b, a
    dot = sum(w * b.get(t, 0.0) for t, w in a.items())
    if not dot:
        return 0.0
    na = math.sqrt(sum(w * w for w in a.values()))
    nb = math.sqrt(sum(w * w for w in b.values()))
    return dot / (na * nb) if na and nb else 0.0


# ---------------------------------------------------------------------------
# Index
# ---------------------------------------------------------------------------
class Entry:
    """One searchable unit: a form, a regulation or one passage of a document."""
    __slots__ = ("item", "kind", "fields", "text", "lead", "ngrams", "concepts", "tokens", "title_tokens")

    def __init__(self, item, kind, fields, text, lead=""):
        self.item = item
        self.kind = kind
        self.fields = fields      # [(text, weight, is_keyword)] for the lexical matcher
        self.text = text          # whole searchable text (used for excerpts and vectors)
        self.lead = lead          # title used as a tie-breaker
        self.ngrams = ngram_counts(text)
        self.concepts = concept_counts(text)
        self.tokens = set(tokens(text))
        self.title_tokens = set(tokens(lead))


def split_passages(text, size=PASSAGE_CHARS, overlap=PASSAGE_OVERLAP):
    """Cut a long text into short passages at sentence / line boundaries."""
    text = re.sub(r"[ \t]+", " ", (text or "")[:MAX_DOC_CHARS]).strip()
    if not text:
        return []
    pieces = [p.strip() for p in re.split(r"(?<=[.!?…])\s+|\n+", text) if p.strip()]
    passages, current = [], ""
    for piece in pieces:
        if current and len(current) + len(piece) + 1 > size:
            passages.append(current)
            current = current[-overlap:].split(" ", 1)[-1] + " " + piece if overlap else piece
        else:
            current = f"{current} {piece}".strip()
        while len(current) > size * 2:           # one very long line without punctuation
            passages.append(current[:size])
            current = current[size - overlap:]
    if current:
        passages.append(current)
    return passages


class Index:
    def __init__(self, entries):
        self.entries = entries
        self.ngram_idf, n = _idf([e.ngrams for e in entries])
        self.concept_idf, _ = _idf([e.concepts for e in entries])
        self.default_ngram_idf = math.log(1 + n) + 1.0
        self.default_concept_idf = math.log(1 + n) + 1.0
        self.ngram_vectors = [_weigh(e.ngrams, self.ngram_idf, self.default_ngram_idf) for e in entries]
        self.concept_vectors = [_weigh(e.concepts, self.concept_idf, self.default_concept_idf) for e in entries]


def form_entry(form):
    """form: dict with code, title, description, category, keywords, fields, required_documents."""
    docs = " ".join(d.get("label", "") for d in form.get("required_documents") or [])
    fields = [(form.get("title", ""), 3, False), (form.get("category", ""), 2, False),
              (form.get("description", ""), 1, False), (docs, 1, False),
              (" ".join(form.get("fields") or []), 1, False)]
    fields += [(k, 4, True) for k in form.get("keywords") or []]
    text = " ".join([form.get("title", ""), form.get("description", ""), docs,
                     " ".join(form.get("keywords") or [])])
    return Entry(form, "form", fields, text, lead=form.get("title", ""))


def regulation_entry(entry):
    """entry: FAQ dict with question, answer, category, keywords, steps, documents."""
    steps = " ".join(entry.get("steps") or [])
    docs = " ".join(entry.get("documents") or [])
    fields = [(entry.get("question", ""), 3, False), (entry.get("category", ""), 2, False),
              (entry.get("answer", ""), 1, False), (steps, 1, False), (docs, 1, False)]
    fields += [(k, 4, True) for k in entry.get("keywords") or []]
    text = " ".join([entry.get("question", ""), entry.get("answer", ""), steps, docs,
                     " ".join(entry.get("keywords") or [])])
    return Entry(entry, "regulation", fields, text, lead=entry.get("question", ""))


def document_entries(doc):
    """doc: dict with filename, text. One entry per passage; filename counts as a title."""
    name = doc.get("filename", "")
    out = []
    passages = split_passages(doc.get("text", "")) or [""]
    for passage in passages:
        fields = [(name, 3, False), (passage, 1, False)]
        out.append(Entry(doc, "document", fields, f"{name}. {passage}".strip(), lead=name))
        out[-1].item = {**doc, "passage": passage}
    return out


# ---------------------------------------------------------------------------
# Query understanding
# ---------------------------------------------------------------------------
# Words that appear in almost every text of a university and say nothing about
# what the student needs; dropped when the query has other meaningful words.
GENERIC = frozenset("""study studies studying studied my own
учеба учебы учебу учебе обучение обучения обучаюсь учусь мою мои мое
оқу оқуға оқудың""".split())


def clean_query(query):
    """Remove generic words ("study") unless nothing else would be left."""
    words = normalize(query).split()
    meaningful = [w for w in words if w not in STOPWORDS and len(w) > 1]
    kept = [w for w in meaningful if w not in GENERIC]
    return " ".join(kept) if kept else query


def understand(query):
    """What the engine took from the query: meaningful words and concepts."""
    words = list(dict.fromkeys(tokens(clean_query(query))))
    concepts = []
    for w in words:
        for cid in concepts_of(w):
            if cid not in concepts:
                concepts.append(cid)
    return {"words": words, "concepts": concepts, "labels": [concept_label(c) for c in concepts]}


def similarity(index, position, q_ngrams, q_concepts):
    """(ngram cosine, concept cosine) of the query against one indexed entry."""
    return (_cosine(q_ngrams, index.ngram_vectors[position]),
            _cosine(q_concepts, index.concept_vectors[position]))


# ---------------------------------------------------------------------------
# Excerpts
# ---------------------------------------------------------------------------
def _sentences(text):
    parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+|\n+", text or "") if p.strip()]
    return parts or [text or ""]


def best_excerpt(entry, q_words, q_concepts, limit=EXCERPT_CHARS):
    """The sentence (or two) of the entry that fits the query best."""
    if entry.kind == "document":
        sentences = _sentences(entry.item.get("passage", ""))
    elif entry.kind == "regulation":
        sentences = _sentences(entry.item.get("answer", "")) + list(entry.item.get("steps") or [])
    else:
        sentences = _sentences(entry.item.get("description", ""))
    sentences = [s for s in sentences if s]
    if not sentences:
        return ""

    def fit(sentence):
        toks = tokens(sentence)
        direct = sum(1 for qw in q_words if any(words_match(qw, t) for t in toks))
        shared = len({c for t in toks for c in concepts_of(t)} & set(q_concepts))
        return direct * 2 + shared

    scored = sorted(range(len(sentences)), key=lambda i: (-fit(sentences[i]), i))
    best = scored[0]
    chosen = sentences[best]
    if len(chosen) < limit // 2 and best + 1 < len(sentences):   # short sentence: add the next one
        chosen = f"{chosen} {sentences[best + 1]}"
    if len(chosen) > limit:
        cut = chosen[:limit].rsplit(" ", 1)[0]
        chosen = cut.rstrip(",;:-") + "…"
    return chosen


def highlight_parts(text, q_words, q_concepts):
    """Split text into [{'text': ..., 'hit': bool}] so the page can mark the words
    that the query hit directly or through a shared concept (rendered with textContent,
    never as HTML)."""
    parts = []
    for chunk in re.split(r"(\s+)", text):
        if not chunk:
            continue
        word = normalize(chunk)
        hit = False
        if word and not chunk.isspace() and word not in STOPWORDS and len(word) > 1:
            hit = any(words_match(qw, word) for qw in q_words) or bool(set(concepts_of(word)) & set(q_concepts))
        if parts and parts[-1]["hit"] == hit:
            parts[-1]["text"] += chunk
        elif hit or not parts or parts[-1]["hit"] != hit:
            parts.append({"text": chunk, "hit": hit})
    return parts


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------
def _lexical_ratio(info, n_words):
    """0..1 from the keyword matcher: field weights + coverage of the query words."""
    if not info["score"]:
        return 0.0
    # 4 (keyword) + 1 (exact word) = 5 points per fully matched word, + phrase bonus
    ceiling = max(1, n_words) * 5 + 3
    return min(1.0, info["score"] / ceiling) * (0.5 + 0.5 * info["coverage"])


def search(query, index, limit=20):
    """Rank the index for a query. Returns (understanding, results).

    Each result: {entry, relevance (0-100), match ('exact' | 'related'),
    matched (words), why (concept labels shared with the query), excerpt (text),
    parts (highlight pieces)}.
    One result per source item (a document is represented by its best passage).
    """
    query = clean_query(query)
    info = understand(query)
    if not info["words"]:
        return info, []
    q_ngrams = _weigh(ngram_counts(query), index.ngram_idf, index.default_ngram_idf)
    q_expanded = concept_counts(query, expand=True)
    q_concepts = _weigh(q_expanded, index.concept_idf, index.default_concept_idf)

    best = {}
    for pos, entry in enumerate(index.entries):
        lex = lexical_score(query, entry.fields)
        lex_part = _lexical_ratio(lex, len(info["words"]))
        ng, cs = similarity(index, pos, q_ngrams, q_concepts)
        # cosine ignores how much of the text is about the concept: one passing mention
        # and a whole paragraph look alike. Scale by the number of shared concept hits.
        shared = sum(min(entry.concepts.get(c, 0), 3) * min(1.0, w) for c, w in q_expanded.items())
        cs *= min(1.0, 0.5 + 0.17 * shared)
        # a shared concept in the title is worth more than one in a long body
        title_concepts = {c for t in entry.title_tokens for c in concepts_of(t)}
        if title_concepts & set(info["concepts"]):
            cs = min(1.0, cs * 1.25 + 0.05)
        blend = W_LEXICAL * lex_part + W_CONCEPT * cs + W_NGRAM * ng
        # a text that shares the query's concepts but no word still deserves a fair
        # score (that is the point of semantic search), so the concept signal alone
        # may carry a result up to ~70 %
        raw = max(blend * 1.3, min(cs, 0.8) * 0.9)
        relevance = round(min(1.0, raw) * 100)
        exact = lex["strong"] and bool(lex["matched"])
        if relevance < (MIN_EXACT if exact else MIN_RELATED):
            continue
        key = (entry.kind, entry.item.get("code") or entry.item.get("id"))
        if key not in best or relevance > best[key][0]:
            best[key] = (relevance, exact, lex["matched"], entry)

    ranked = sorted(best.values(), key=lambda r: (-r[0], not r[1], r[3].lead.lower()))
    wanted = list(q_expanded)       # direct and related concepts: used for excerpts and "why"
    results = []
    for relevance, exact, matched, entry in ranked[:limit]:
        excerpt = best_excerpt(entry, info["words"], wanted)
        shared = sorted((c for c in wanted if entry.concepts.get(c)), key=lambda c: -entry.concepts[c])
        results.append({
            "entry": entry,
            "relevance": relevance,
            "match": "exact" if exact else "related",
            "matched": matched,
            "why": [concept_label(c) for c in shared[:3]],   # what the item is about, in the query's terms
            "excerpt": excerpt,
            "parts": highlight_parts(excerpt, info["words"], wanted) if excerpt else [],
        })
    return info, results
