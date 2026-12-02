"""US9 Check Missing Information — checks a completed form before submission.

    check_form(text, form, known_codes=(), account_name=None) -> {
        "readable":   bool,          # text could be extracted
        "recognized": bool,          # it is the UniFlow template of this form
        "fields":     {label: value or None},
        "issues":     [{"type", "field", "message"}],   # block submission
        "warnings":   [str],                            # shown, do not block
    }

`form` is a dict: {code, title, labels: [...]} where labels are the lines of
the template ("Full name", "Student ID", ..., "Date"). A label ending with
"(optional)", "(if any)" or "(if known)" may stay empty.

The check reads lines like "Full name: Aigerim Sadykova". A value made only
of underscores, dots or dashes counts as empty. Some fields are also checked
for format (email, phone, student ID, date, number of copies).
Pure function: no Flask, no database.
"""
import re

OPTIONAL_MARKERS = ("(optional)", "(if any)", "(if known)")
SIGNATURE = "Signature"
DATE = "Date"
_BLANK = re.compile(r"[_\.\-–—\s]+")
_CODE_MARK = re.compile(r"\b([A-Z][A-Z0-9-]{2,})\s*·")
_DATE = re.compile(r"\b(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}-\d{2}-\d{2})\b")


def is_optional(label):
    return label.strip().lower().endswith(OPTIONAL_MARKERS)


def _label_pattern(label):
    parts = [re.escape(p) for p in label.split()]
    body = r"\s+".join(parts).replace("–", "[–-]").replace(r"\–", "[–-]")
    return re.compile(r"(?<![\w])" + body + r"\s*:", re.IGNORECASE)


def parse_fields(text, labels):
    """{label: raw value or None if the label is not in the text}."""
    all_labels = list(dict.fromkeys(list(labels) + [SIGNATURE]))
    patterns = {lab: _label_pattern(lab) for lab in all_labels}
    found = {}
    for line in (text or "").splitlines():
        hits = []
        for lab, pat in patterns.items():
            m = pat.search(line)
            if m:
                hits.append((m.start(), m.end(), lab))
        # longer labels win when one label is inside another ("Program" vs "Current program")
        hits.sort(key=lambda h: (h[0], -(h[1] - h[0])))
        kept = []
        for h in hits:
            if not any(h[0] < k[1] and k[0] < h[1] for k in kept):
                kept.append(h)
        kept.sort()
        for i, (start, end, lab) in enumerate(kept):
            stop = kept[i + 1][0] if i + 1 < len(kept) else len(line)
            if lab not in found:
                found[lab] = line[end:stop].strip()
    return {lab: found.get(lab) for lab in all_labels}


def is_filled(value):
    return bool(value) and bool(_BLANK.sub("", value))


def clean(value):
    """The value without the template's blank line (underscores) around it."""
    if not is_filled(value):
        return None
    return re.sub(r"\s+", " ", re.sub(r"_+", " ", value)).strip(" .-–—")


def format_problem(label, value):
    """A message if the value has a wrong format, else None."""
    low = label.lower()
    v = value.strip()
    digits = re.sub(r"\D", "", v)
    if "email" in low and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
        return f"{label}: “{v}” is not a valid email address."
    if "phone" in low and len(digits) < 10:
        return f"{label}: enter the full phone number (at least 10 digits)."
    if low == "student id" and len(digits) < 6:
        return f"{label}: enter your student ID number."
    if low == "date" and not _DATE.search(v):
        return f"{label}: write the date as DD.MM.YYYY."
    if "number of copies" in low and not (digits and 0 < int(digits) <= 20):
        return f"{label}: enter a number of copies from 1 to 20."
    return None


def _names_differ(written, account):
    a = set(re.findall(r"\w+", (written or "").lower()))
    b = set(re.findall(r"\w+", (account or "").lower()))
    return bool(a and b and not (a & b))


def check_form(text, form, known_codes=(), account_name=None):
    result = {"readable": bool(text), "recognized": False, "fields": {}, "issues": [], "warnings": []}
    if not text:
        result["warnings"].append(
            "The completed form could not be read (scan or photo), so its fields were not checked. "
            "Make sure every field is filled in and the form is signed.")
        return result

    marks = set(_CODE_MARK.findall(text))
    other = sorted(c for c in marks if c != form["code"] and c in set(known_codes))
    if other and form["code"] not in marks:
        result["issues"].append({"type": "wrong_form", "field": None,
                                 "message": f"The attached file is the template of another form ({other[0]}), "
                                            f"not “{form['title']}”."})
        return result

    labels = list(form["labels"])
    raw = parse_fields(text, labels)
    present = [lab for lab in labels if raw.get(lab) is not None]
    result["recognized"] = (form["code"] in marks or form["title"].lower() in text.lower()
                            or len(present) * 2 >= len(labels))
    result["fields"] = {lab: clean(raw.get(lab)) for lab in labels}
    if not result["recognized"]:
        result["warnings"].append(
            "This file does not look like the UniFlow template of this form, so its fields were not "
            "checked automatically. Make sure it contains: " + ", ".join(labels) + ".")
        return result

    for lab in labels:
        value = raw.get(lab)
        if not is_filled(value):
            if not is_optional(lab):
                what = "is empty" if value is not None else "is missing from the form"
                result["issues"].append({"type": "missing_field", "field": lab,
                                         "message": f"“{lab}” {what}."})
            continue
        problem = format_problem(lab, clean(value))
        if problem:
            result["issues"].append({"type": "invalid_field", "field": lab, "message": problem})

    if not is_filled(raw.get(SIGNATURE)):
        result["warnings"].append("The form does not seem to be signed. Sign it before you submit, "
                                  "or the office may return it.")
    name = result["fields"].get("Full name")
    if name and account_name and _names_differ(name, account_name):
        result["warnings"].append(f"The name on the form (“{name}”) differs from your account name "
                                  f"(“{account_name}”).")
    return result
