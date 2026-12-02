"""US11 Automatically Route Request — chooses the department for a request.

    route(form, text, rules, default_department) -> {
        "department": department code,
        "rule":       the matching rule dict, or None (default used),
        "matched":    words of the request that matched the rule,
        "reason":     short explanation shown to the student,
    }

form  = {code, category, department}   (department may be None)
text  = comment + text of the completed form
rules = [{id, name, priority, form_code, category, keywords, department, active}]

Rules are tried by priority (lower first, then id). A rule matches when every
condition it has is true: same form code, same category, and at least one of
its keywords occurs in the text (words are compared up to their ending, so
"общежитии" matches "общежитие"). Pure function: no Flask, no database.
"""
from .search import normalize, words_match


def keyword_hits(text, keywords):
    words = normalize(text).split()
    hits = []
    for kw in keywords or []:
        parts = normalize(kw).split()
        if not parts:
            continue
        if len(parts) == 1:
            if any(words_match(parts[0], w) for w in words):
                hits.append(kw)
        else:
            n = len(parts)
            if any(all(words_match(p, w) for p, w in zip(parts, words[i:i + n]))
                   for i in range(len(words) - n + 1)):
                hits.append(kw)
    return hits


def rule_matches(rule, form, text):
    if not rule.get("active", True):
        return None
    if rule.get("form_code") and rule["form_code"] != form["code"]:
        return None
    if rule.get("category") and rule["category"] != form.get("category"):
        return None
    if rule.get("keywords"):
        hits = keyword_hits(text, rule["keywords"])
        return hits or None
    return []


def route(form, text, rules, default_department):
    ordered = sorted(rules, key=lambda r: (r.get("priority", 100), r.get("id") or 0))
    for rule in ordered:
        hits = rule_matches(rule, form, text)
        if hits is None:
            continue
        if hits:
            reason = f"matched words: {', '.join(hits[:3])}"
        elif rule.get("form_code"):
            reason = "the office responsible for this form"
        else:
            reason = f"the office for {rule.get('category')} requests"
        return {"department": rule["department"], "rule": rule, "matched": hits, "reason": reason}
    return {"department": default_department, "rule": None, "matched": [],
            "reason": "no rule matched, sent to the default office"}
