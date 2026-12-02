"""US15: a small multilingual thesaurus of university concepts.

Each concept groups words of English, Russian and Kazakh that mean the same
or nearly the same thing for a student ("postpone", "extend", "deadline",
"отсрочка", "мерзім" -> DELAY). A query and a text that share a concept are
related even when they share no word, which is what lets a student find the
right form without knowing its official name.

RELATED links say that one concept often leads to another in university
life (a student who wants to *extend a deadline* is often looking for an
academic leave, a retake or a payment plan). They are applied to the query
only, with a lower weight, so direct matches always rank first.

Words are matched by stem (`ai.search.words_match`), so endings do not matter
for words of 4+ letters; list the common stems of a word, not every form.
Edit CONCEPTS to teach the search new words - no other code changes needed.
"""
from .search import normalize, words_match

# id: (label shown to the user, "english words", "russian words", "kazakh words")
CONCEPTS = {
    "delay": ("Postponement / extension",
              "extend extension extended extending postpone postponement delay "
              "delayed prolong prolongation reschedule deadline deadlines overdue late later",
              "продлить продление продлевать продлен перенос перенести отсрочка отсрочить отложить срок "
              "сроки дедлайн просрочка просрочить позже задержка",
              "ұзарту ұзартуға мерзім мерзімі мерзімін кейінге созу қалдыру"),
    "leave": ("Academic leave / break",
              "leave sabbatical pause break freeze suspend suspension hiatus gap",
              "академ академка академический академический отпуск перерыв пауза заморозить приостановить "
              "приостановка",
              "демалыс үзіліс тоқтату тоқтатылуы академиялық"),
    "return": ("Return / reinstatement",
               "return comeback resume reinstate reinstatement restore restoration",
               "вернуться возвращение восстановление восстановиться восстановить выход выйти возобновить",
               "қайту оралу қалпына қайта"),
    "withdraw": ("Withdrawal / leaving the university",
                 "withdraw withdrawal dropout quit expel expelled expulsion terminate",
                 "отчисление отчислить отчислен отчислили бросить",
                 "шығару шығу оқудан"),
    "certificate": ("Certificate / proof",
                    "certificate proof confirmation confirm verification attest spravka",
                    "справка справку справки подтверждение подтвердить подтверждающий",
                    "анықтама растау"),
    "transcript": ("Transcript / grades",
                   "transcript grades marks gpa record scores results",
                   "транскрипт оценки баллы успеваемость ведомость",
                   "бағалар транскрипт үлгерім"),
    "military": ("Military service",
                 "military army conscription draft recruit enlistment deferment",
                 "военкомат военный военная армия призыв воинский призывник воинская",
                 "әскери әскер әскерге"),
    "transfer": ("Transfer / change of program",
                 "transfer switch change major program specialty move",
                 "перевод перевестись перейти сменить смена специальность направление",
                 "ауысу ауыстыру мамандық"),
    "housing": ("Dormitory / housing",
                "dormitory dorm housing hostel accommodation room lodging residence live lives living stay",
                "общежитие общага общежития жилье жить живу проживать комната проживание заселение",
                "жатақхана жатақханаға орналасу тұру"),
    "exam_fail": ("Failed exam / retake",
                  "retake resit failed fail failure exam exams debt summer",
                  "пересдача пересдать провал провалил завалил экзамен экзамены долг летний семестр",
                  "қайта тапсыру емтихан қарыз жазғы"),
    "fees": ("Tuition fees",
             "tuition fee fees payment pay pays paid paying cost price contract money",
             "плата оплата оплатить платить заплатить стоимость цена контракт деньги",
             "ақы ақысы төлем құны ақша"),
    "installment": ("Payment in installments",
                    "installment installments instalment split parts plan",
                    "рассрочка рассрочку частями взнос взносы",
                    "бөліп бөлшектеп"),
    "discount": ("Discount / scholarship",
                 "discount scholarship grant aid financial benefit waiver cheaper reduce",
                 "скидка скидку стипендия стипендию грант льгота льготы помощь снижение",
                 "жеңілдік шәкіртақы"),
    "id_card": ("Student ID card",
                "badge card pass identity",
                "студенческий билет карта пропуск",
                "студенттік билет карта"),
    "lost": ("Lost / damaged / replacement",
             "lost lose stolen replacement duplicate damaged broken",
             "потерял потеряла потеряли утерян утеря украли дубликат повреждена сломана",
             "жоғалтты жоғалу ұрланды телнұсқа"),
    "admission": ("Admission / applicants",
                  "admission admit applicant entrance enroll enrollment enrolment unt",
                  "поступление поступить абитуриент ент вступительный зачисление",
                  "түсу талапкер қабылдау ент"),
    "submit": ("Submitting an application",
               "submit submission hand deliver portal online send",
               "подать подача сдать отправить подавать",
               "тапсыру жіберу"),
    "attachments": ("Required attachments",
                    "attach attachment copy copies required requirements checklist",
                    "приложить приложение копия копии требуется требования перечень",
                    "қоса тіркеу көшірме талап"),
    "health": ("Medical / health",
               "medical health clinic doctor illness sick sickness hospital treatment disease",
               "медицинская медицинский болезнь больничный болен здоровье врач клиника больница лечение",
               "медициналық ауру денсаулық дәрігер емхана"),
    "family": ("Family reasons",
               "family childcare baby pregnancy maternity parent child",
               "семья семейные ребенок декрет беременность материнство",
               "отбасы бала жүктілік"),
    "identity": ("Identity documents",
                 "passport identity iin",
                 "паспорт удостоверение личности иин",
                 "төлқұжат куәлік жеке"),
}

# concept -> {related concept: weight}. Query-side only, weight < 1.
RELATED = {
    "delay": {"leave": 1.3, "exam_fail": 0.9, "installment": 0.9},
    "leave": {"health": 0.3, "return": 0.3, "family": 0.3},
    "withdraw": {"leave": 0.3, "transfer": 0.3},
    "fees": {"installment": 0.8, "discount": 0.8},
    "installment": {"fees": 0.6},
    "discount": {"fees": 0.6},
    "lost": {"id_card": 0.6},
    "id_card": {"lost": 0.2},
    "health": {"leave": 0.5, "certificate": 0.3},
    "family": {"leave": 0.5},
    "military": {"delay": 0.3, "certificate": 0.4},
    "return": {"leave": 0.5},
}

_BUCKETS = {}        # first three letters -> [(term, concept id)]


def _build():
    for cid, (_label, *langs) in CONCEPTS.items():
        for chunk in langs:
            for term in normalize(chunk).split():
                if len(term) > 1:
                    _BUCKETS.setdefault(term[:3], []).append((term, cid))


_build()
_CACHE = {}


def concepts_of(word):
    """Ids of the concepts a (normalized) word belongs to, [] when it has none."""
    word = normalize(word)
    if word in _CACHE:
        return _CACHE[word]
    found = []
    for term, cid in _BUCKETS.get(word[:3], ()):
        if cid not in found and words_match(word, term):
            found.append(cid)
    _CACHE[word] = found
    return found


def concept_label(cid):
    return CONCEPTS[cid][0]


def related_of(cid):
    return RELATED.get(cid, {})
