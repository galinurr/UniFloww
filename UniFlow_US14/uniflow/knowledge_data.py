"""US6 prepared data: the forms catalogue (task 1) and the procedures
knowledge base (task 4).

`flask seed` copies both lists into PostgreSQL (tables `university_forms`
and `faq_entries`) and generates a DOCX template for every form, so the
running app only ever reads the database. Edit this file and run
`flask seed` again to update the data (rows are matched by `code`).

SAMPLE DATA. Titles, steps and documents describe typical procedures of a
Kazakhstani university; they are prepared for the demo and must be checked
with the real SDU offices before the app is used by students. Every answer
and every generated form says so.

Keywords are written in English, Russian and Kazakh so that a request in
any of the three languages finds the item.
"""

CATEGORIES = {
    "academic": "Academic",
    "certificates": "Certificates",
    "admission": "Admission",
    "finance": "Finance",
    "housing": "Housing",
    "exams": "Exams",
    "military": "Military",
    "general": "General",
}

# fields: blank lines printed on the generated DOCX template (besides the
# common header: full name, student ID, faculty, phone, email).
FORMS = [
    {
        "code": "ACAD-LEAVE",
        "title": "Application for academic leave",
        "category": "academic",
        "department": "DEAN",
        "description": "Ask to pause your studies for health, military service, family or other "
                       "serious reasons. Attach a document that confirms the reason.",
        "keywords": ["academic leave", "take a break", "pause studies", "medical leave", "sabbatical",
                     "академический отпуск", "академ", "академка", "взять перерыв", "приостановить учебу",
                     "академиялық демалыс", "демалыс"],
        "fields": ["Reason for academic leave", "Requested period (from – to)",
                   "Supporting document attached"],
    },
    {
        "code": "LEAVE-RETURN",
        "title": "Application for return from academic leave",
        "category": "academic",
        "department": "DEAN",
        "description": "Ask to continue your studies after academic leave and to be placed in a group "
                       "for the next semester.",
        "keywords": ["return from academic leave", "come back after leave", "resume studies",
                     "выход из академического отпуска", "выйти из академа", "вернуться к учебе",
                     "демалыстан шығу", "оқуды жалғастыру"],
        "fields": ["Academic leave order number", "Semester to continue from", "Program / group"],
    },
    {
        "code": "CERT-STUDY",
        "title": "Request for a certificate of study",
        "category": "certificates",
        "department": "REG",
        "description": "Official certificate confirming that you are a student (enrollment certificate). "
                       "Often needed for a visa, a bank, social benefits or an employer.",
        "keywords": ["certificate of study", "enrollment certificate", "proof of enrollment", "proof of study",
                     "справка", "справка с места учебы", "справка об обучении", "справка для визы",
                     "справка по месту требования", "анықтама", "оқу орнынан анықтама"],
        "fields": ["Where the certificate will be presented", "Language (KZ / RU / EN)",
                   "Number of copies"],
    },
    {
        "code": "TRANSCRIPT",
        "title": "Request for an official transcript",
        "category": "certificates",
        "department": "REG",
        "description": "Official list of your courses, credits, grades and GPA, signed and stamped by the "
                       "Registrar's Office.",
        "keywords": ["transcript", "official transcript", "grades", "gpa", "academic record",
                     "транскрипт", "выписка оценок", "оценки", "успеваемость",
                     "транскрипт алу", "бағалар"],
        "fields": ["Language (KZ / RU / EN)", "Number of copies", "Purpose"],
    },
    {
        "code": "MIL-CERT",
        "title": "Request for a certificate for the military office",
        "category": "military",
        "department": "MIL",
        "description": "Certificate for the district military registration office (form No. 4) that gives "
                       "a full-time student a deferment from conscription.",
        "keywords": ["military office", "military registration", "deferment", "conscription", "army",
                     "военкомат", "отсрочка", "отсрочка от армии", "приписное", "армия", "форма 4",
                     "әскери", "әскери комиссариат", "кейінге қалдыру"],
        "fields": ["District military office", "Registration certificate number"],
    },
    {
        "code": "TRANSFER",
        "title": "Application for transfer",
        "category": "academic",
        "department": "DEAN",
        "description": "Transfer to another educational program inside the university, or from / to "
                       "another university.",
        "keywords": ["transfer", "change program", "change major", "change specialty", "move to another university",
                     "перевод", "перевестись", "сменить специальность", "сменить программу",
                     "перевод в другой вуз", "ауысу", "мамандықты ауыстыру"],
        "fields": ["Current program", "Requested program / university", "Reason for transfer"],
    },
    {
        "code": "REINSTATE",
        "title": "Application for reinstatement",
        "category": "academic",
        "department": "DEAN",
        "description": "Ask to be reinstated as a student after you were expelled or left the university.",
        "keywords": ["reinstatement", "reinstate", "return to university", "restore student status",
                     "восстановление", "восстановиться", "вернуться в университет",
                     "қалпына келтіру", "оқуға қайта алу"],
        "fields": ["Expulsion order number and date", "Program", "Course (year) to continue"],
    },
    {
        "code": "WITHDRAW",
        "title": "Application for withdrawal at own request",
        "category": "academic",
        "department": "DEAN",
        "description": "Leave the university of your own will. You will receive your documents and an "
                       "academic certificate of the courses you completed.",
        "keywords": ["withdrawal", "withdraw", "drop out", "quit university", "leave the university",
                     "отчисление", "отчислиться", "по собственному желанию", "забрать документы",
                     "оқудан шығу", "өз еркімен"],
        "fields": ["Reason (optional)", "Date of withdrawal"],
    },
    {
        "code": "DORM",
        "title": "Application for a dormitory place",
        "category": "housing",
        "department": "DORM",
        "description": "Ask for a place in the student dormitory for the academic year.",
        "keywords": ["dormitory", "dorm", "housing", "hostel", "accommodation", "room",
                     "общежитие", "общага", "заселение", "место в общежитии", "проживание",
                     "жатақхана", "жатақханаға орналасу"],
        "fields": ["Academic year", "Home city / region", "Benefit category (if any)"],
    },
    {
        "code": "RETAKE",
        "title": "Application for a retake / summer semester",
        "category": "exams",
        "department": "ACAD",
        "description": "Register for a retake of a failed course (FX / F) or for a course in the paid "
                       "summer semester.",
        "keywords": ["retake", "resit", "summer semester", "fx", "failed exam", "academic debt",
                     "пересдача", "пересдать", "летний семестр", "академическая задолженность", "завалил",
                     "қайта тапсыру", "жазғы семестр", "академиялық қарыз"],
        "fields": ["Course code and name", "Final grade received", "Semester"],
    },
    {
        "code": "TUITION-INSTALL",
        "title": "Application for tuition payment in installments",
        "category": "finance",
        "department": "FIN",
        "description": "Ask to split the tuition fee for the year into several payments.",
        "keywords": ["installment", "installments", "tuition", "payment plan", "pay in parts", "tuition fee",
                     "рассрочка", "оплата", "оплата обучения", "платить частями",
                     "бөліп төлеу", "төлем", "оқу ақысы"],
        "fields": ["Contract number", "Requested payment schedule"],
    },
    {
        "code": "DISCOUNT",
        "title": "Application for a tuition discount",
        "category": "finance",
        "department": "FIN",
        "description": "Apply for a social or academic discount on the tuition fee.",
        "keywords": ["discount", "scholarship", "tuition discount", "financial aid", "social support",
                     "скидка", "скидка на обучение", "стипендия", "материальная помощь", "льгота",
                     "жеңілдік", "стипендия алу", "әлеуметтік көмек"],
        "fields": ["Discount type (social / academic)", "Contract number", "Supporting documents attached"],
    },
    {
        "code": "ID-DUPLICATE",
        "title": "Request for a duplicate student ID card",
        "category": "general",
        "department": "REG",
        "description": "Get a new student ID card if yours was lost or damaged.",
        "keywords": ["student id", "id card", "lost card", "duplicate", "student card",
                     "студенческий", "студенческий билет", "потерял студенческий", "дубликат",
                     "студенттік билет", "жоғалттым"],
        "fields": ["What happened (lost / damaged)", "Old card number (if known)"],
    },
    {
        "code": "ADMISSION",
        "title": "Admission application (for applicants)",
        "category": "admission",
        "department": "ADM",
        "description": "Application of a future student for admission to a bachelor's program.",
        "keywords": ["admission", "apply", "applicant", "enroll", "entrance", "unt",
                     "поступление", "поступить", "абитуриент", "зачисление", "ент",
                     "оқуға түсу", "талапкер", "қабылдау"],
        "fields": ["Program chosen (1st and 2nd choice)", "UNT certificate number and score",
                   "School and graduation year"],
    },
    {
        "code": "GENERAL",
        "title": "General application",
        "category": "general",
        "department": None,   # US11: routed by its content, see ROUTING_RULES
        "description": "A free-form application to the university when no specific form fits. "
                       "UniFlow sends it to the right office based on what you write.",
        "keywords": ["free form", "free-form", "other question", "обращение", "свободной форме",
                     "еркін түрде"],
        "fields": ["Subject", "Request text"],
    },
]


FAQ = [
    {
        "code": "FAQ-ACAD-LEAVE",
        "category": "academic",
        "question": "How do I take academic leave?",
        "answer": "Fill in the Application for academic leave and attach a document that confirms the "
                  "reason: a medical report from a clinic, a military summons, or a childcare document. "
                  "Submit the application with a copy of your ID to the Dean's Office. The Dean's Office "
                  "reviews it and an order is issued; your status changes after the order is signed.",
        "keywords": ["academic leave", "take a break", "medical leave", "академический отпуск", "академ",
                     "академка", "академиялық демалыс"],
        "forms": ["ACAD-LEAVE"],
    },
    {
        "code": "FAQ-LEAVE-RETURN",
        "category": "academic",
        "question": "How do I come back after academic leave?",
        "answer": "Before the semester starts, submit the Application for return from academic leave to "
                  "the Dean's Office. If you have course differences because the program changed, your "
                  "advisor will list them and you will need to close them.",
        "keywords": ["return from academic leave", "come back", "выход из академа",
                     "выход из академического отпуска", "демалыстан шығу"],
        "forms": ["LEAVE-RETURN"],
    },
    {
        "code": "FAQ-CERT-STUDY",
        "category": "certificates",
        "question": "How do I get a certificate of study (spravka)?",
        "answer": "Submit the Request for a certificate of study to the Registrar's Office. Write where the "
                  "certificate will be presented and in which language you need it. You need your student "
                  "ID card to collect it.",
        "keywords": ["certificate of study", "enrollment certificate", "proof of study", "справка",
                     "справка с места учебы", "справка об обучении", "анықтама"],
        "forms": ["CERT-STUDY"],
    },
    {
        "code": "FAQ-TRANSCRIPT",
        "category": "certificates",
        "question": "How can I get an official transcript?",
        "answer": "Submit the Request for an official transcript to the Registrar's Office and choose the "
                  "language and the number of copies. An official transcript is signed and stamped; an "
                  "unofficial list of grades is available in your student portal.",
        "keywords": ["transcript", "grades", "gpa", "транскрипт", "выписка оценок", "бағалар"],
        "forms": ["TRANSCRIPT"],
    },
    {
        "code": "FAQ-MILITARY",
        "category": "military",
        "question": "How do I get a deferment from military service?",
        "answer": "Request a certificate for the military office from the Military Department, then take "
                  "it to your district military registration office together with your registration "
                  "certificate. The deferment is granted by the military office, not by the university.",
        "keywords": ["military", "deferment", "army", "военкомат", "отсрочка", "армия", "әскери",
                     "кейінге қалдыру"],
        "forms": ["MIL-CERT"],
    },
    {
        "code": "FAQ-TRANSFER",
        "category": "academic",
        "question": "How can I transfer to another program or university?",
        "answer": "Fill in the Application for transfer. For a transfer inside the university you need the "
                  "approval of both Dean's Offices and your transcript; the difference in courses is "
                  "calculated and you may need to complete extra courses. For a transfer to another "
                  "university you first get an acceptance from that university, then apply here for "
                  "release of your documents.",
        "keywords": ["transfer", "change major", "change program", "перевод", "перевестись",
                     "сменить специальность", "ауысу"],
        "forms": ["TRANSFER", "TRANSCRIPT"],
    },
    {
        "code": "FAQ-REINSTATE",
        "category": "academic",
        "question": "Can I be reinstated after expulsion?",
        "answer": "Yes, submit the Application for reinstatement to the Dean's Office. Reinstatement is "
                  "usually possible at the start of a semester; you will need to close any course "
                  "differences and sign a new contract if your studies are paid.",
        "keywords": ["reinstatement", "reinstate", "expelled", "восстановление", "восстановиться",
                     "отчислили", "қалпына келтіру"],
        "forms": ["REINSTATE"],
    },
    {
        "code": "FAQ-WITHDRAW",
        "category": "academic",
        "question": "How do I withdraw from the university?",
        "answer": "Submit the Application for withdrawal at own request to the Dean's Office. Before you "
                  "get your documents back, return library books, settle any tuition debt and move out of "
                  "the dormitory if you live there. You will receive an academic certificate with the "
                  "courses you completed.",
        "keywords": ["withdraw", "withdrawal", "drop out", "отчисление", "отчислиться", "забрать документы",
                     "оқудан шығу"],
        "forms": ["WITHDRAW"],
    },
    {
        "code": "FAQ-DORM",
        "category": "housing",
        "question": "How do I get a place in the dormitory?",
        "answer": "Submit the Application for a dormitory place to the Student Housing office before the "
                  "academic year. Attach a copy of your ID, photos and a medical certificate; students from "
                  "benefit categories attach a document that confirms the benefit. Places are limited, so "
                  "priority categories are settled first.",
        "keywords": ["dormitory", "dorm", "housing", "общежитие", "общага", "заселение", "жатақхана"],
        "forms": ["DORM"],
    },
    {
        "code": "FAQ-RETAKE",
        "category": "exams",
        "question": "What should I do if I failed an exam?",
        "answer": "With an FX grade you can retake the final exam in the same session — register through "
                  "the Office of Academic Affairs. With an F grade you must take the course again, for "
                  "example in the paid summer semester: fill in the Application for a retake / summer "
                  "semester.",
        "keywords": ["failed exam", "retake", "fx", "summer semester", "пересдача", "завалил экзамен",
                     "летний семестр", "қайта тапсыру"],
        "forms": ["RETAKE"],
    },
    {
        "code": "FAQ-INSTALL",
        "category": "finance",
        "question": "Can I pay tuition in installments?",
        "answer": "Yes, submit the Application for tuition payment in installments to Finance and "
                  "Accounting with your contract number and the schedule you propose. Payments must follow "
                  "the approved schedule, otherwise you may not be admitted to exams.",
        "keywords": ["installments", "tuition", "payment", "рассрочка", "оплата обучения", "бөліп төлеу",
                     "оқу ақысы"],
        "forms": ["TUITION-INSTALL"],
    },
    {
        "code": "FAQ-DISCOUNT",
        "category": "finance",
        "question": "How do I apply for a tuition discount?",
        "answer": "Fill in the Application for a tuition discount and attach documents that confirm your "
                  "category (for a social discount — documents about family status; for an academic "
                  "discount — your transcript). Finance and Accounting reviews applications at the start of "
                  "each semester.",
        "keywords": ["discount", "scholarship", "financial aid", "скидка", "стипендия", "льгота",
                     "жеңілдік"],
        "forms": ["DISCOUNT", "TRANSCRIPT"],
    },
    {
        "code": "FAQ-ID",
        "category": "general",
        "question": "I lost my student ID card. What should I do?",
        "answer": "Submit the Request for a duplicate student ID card to the Registrar's Office. Write "
                  "whether the card was lost or damaged; a damaged card should be handed in.",
        "keywords": ["lost student id", "student card", "duplicate", "потерял студенческий",
                     "студенческий билет", "студенттік билет"],
        "forms": ["ID-DUPLICATE"],
    },
    {
        "code": "FAQ-ADMISSION",
        "category": "admission",
        "question": "What documents do I need for admission?",
        "answer": "Applicants usually submit the Admission application, an ID document, the school leaving "
                  "certificate with its supplement, the UNT certificate, photos and a medical certificate. "
                  "Check the program requirements and deadlines with the Admissions Office.",
        "keywords": ["admission", "apply", "applicant", "documents for admission", "поступление",
                     "абитуриент", "документы для поступления", "ент", "оқуға түсу", "талапкер"],
        "forms": ["ADMISSION"],
    },
    {
        "code": "FAQ-SUBMIT",
        "category": "general",
        "question": "Where and how do I submit an application?",
        "answer": "Download the form in UniFlow, fill it in and sign it. Bring it to the office shown on the "
                  "form (Registrar's Office, Dean's Office, Finance and Accounting and so on) together with "
                  "the attached documents, or send it the way the office tells you. Keep a copy for "
                  "yourself.",
        "keywords": ["submit", "where to submit", "how to apply", "куда подавать", "как подать заявление",
                     "подать заявление", "қайда тапсыру", "өтініш беру"],
        "forms": [],
    },
]


# ---------------------------------------------------------------------------
# US7: required documents and steps for every procedure.
# Shown under the assistant's answer as two separate lists, so an answer
# always says WHAT to bring and WHAT to do. Taken from the answers above —
# nothing new is introduced here. SAMPLE DATA, see the note at the top.
# ---------------------------------------------------------------------------
FAQ_DETAILS = {
    "FAQ-ACAD-LEAVE": {
        "documents": ["Application for academic leave",
                      "Document confirming the reason (medical report, military summons or childcare document)",
                      "Copy of your ID card"],
        "steps": ["Fill in the Application for academic leave",
                  "Attach the document that confirms the reason and a copy of your ID",
                  "Submit everything to the Dean's Office",
                  "The Dean's Office reviews the application and an order is issued",
                  "Your status changes after the order is signed"],
    },
    "FAQ-LEAVE-RETURN": {
        "documents": ["Application for return from academic leave"],
        "steps": ["Submit the application to the Dean's Office before the semester starts",
                  "If the program changed, your advisor lists the course differences",
                  "Close the course differences"],
    },
    "FAQ-CERT-STUDY": {
        "documents": ["Request for a certificate of study", "Student ID card (to collect the certificate)"],
        "steps": ["Fill in the request: where the certificate will be presented and the language",
                  "Submit it to the Registrar's Office",
                  "Collect the certificate with your student ID card"],
    },
    "FAQ-TRANSCRIPT": {
        "documents": ["Request for an official transcript"],
        "steps": ["Fill in the request and choose the language and the number of copies",
                  "Submit it to the Registrar's Office",
                  "Receive the signed and stamped transcript"],
    },
    "FAQ-MILITARY": {
        "documents": ["Request for a certificate for the military office", "Military registration certificate"],
        "steps": ["Request the certificate from the Military Department",
                  "Take it with your registration certificate to the district military registration office",
                  "The military office grants the deferment"],
    },
    "FAQ-TRANSFER": {
        "documents": ["Application for transfer", "Transcript",
                      "Acceptance from the other university (for an external transfer)"],
        "steps": ["Fill in the Application for transfer",
                  "Inside the university: get the approval of both Dean's Offices and attach your transcript",
                  "Complete the extra courses if a course difference is found",
                  "To another university: get its acceptance first, then apply here for release of your documents"],
    },
    "FAQ-REINSTATE": {
        "documents": ["Application for reinstatement", "New contract (if your studies are paid)"],
        "steps": ["Submit the application to the Dean's Office, usually at the start of a semester",
                  "Close any course differences",
                  "Sign a new contract if your studies are paid"],
    },
    "FAQ-WITHDRAW": {
        "documents": ["Application for withdrawal at own request"],
        "steps": ["Submit the application to the Dean's Office",
                  "Return library books, settle any tuition debt and move out of the dormitory",
                  "Get your documents back and receive the academic certificate"],
    },
    "FAQ-DORM": {
        "documents": ["Application for a dormitory place", "Copy of your ID card", "Photos",
                      "Medical certificate", "Document confirming a benefit (benefit categories only)"],
        "steps": ["Fill in the Application for a dormitory place before the academic year",
                  "Attach the copy of your ID, photos and the medical certificate",
                  "Submit everything to the Student Housing office",
                  "Priority categories are settled first, then the remaining places"],
    },
    "FAQ-RETAKE": {
        "documents": ["Application for a retake / summer semester (grade F)"],
        "steps": ["FX grade: register for the retake through the Office of Academic Affairs in the same session",
                  "F grade: fill in the Application for a retake / summer semester",
                  "Take the course again, for example in the paid summer semester"],
    },
    "FAQ-INSTALL": {
        "documents": ["Application for tuition payment in installments", "Your contract number",
                      "Proposed payment schedule"],
        "steps": ["Fill in the application with your contract number and the schedule you propose",
                  "Submit it to Finance and Accounting",
                  "Pay according to the approved schedule to stay admitted to exams"],
    },
    "FAQ-DISCOUNT": {
        "documents": ["Application for a tuition discount",
                      "Documents confirming your category (family status documents or your transcript)"],
        "steps": ["Fill in the Application for a tuition discount",
                  "Attach the documents that confirm your category",
                  "Submit it to Finance and Accounting at the start of the semester"],
    },
    "FAQ-ID": {
        "documents": ["Request for a duplicate student ID card", "The damaged card (if it was damaged)"],
        "steps": ["Fill in the request and write whether the card was lost or damaged",
                  "Submit it to the Registrar's Office, handing in a damaged card"],
    },
    "FAQ-ADMISSION": {
        "documents": ["Admission application", "ID document", "School leaving certificate with its supplement",
                      "UNT certificate", "Photos", "Medical certificate"],
        "steps": ["Check the program requirements and deadlines with the Admissions Office",
                  "Prepare the documents",
                  "Submit the Admission application with the documents"],
    },
    "FAQ-SUBMIT": {
        "documents": ["The filled-in and signed form", "The documents the form asks you to attach"],
        "steps": ["Download the form in UniFlow, fill it in and sign it",
                  "Submit it online in UniFlow (Requests) or bring it to the office shown on the form",
                  "Keep a copy for yourself"],
    },
}


# ---------------------------------------------------------------------------
# US8: supporting documents a request must include, per form.
# The completed form itself is always required (slot "form"); these are the
# extra attachments. key = slot name in the upload, label = shown to the user.
# Forms without an entry need only the completed form. SAMPLE DATA.
# ---------------------------------------------------------------------------
REQUIRED_DOCUMENTS = {
    "ACAD-LEAVE": [
        {"key": "reason_proof", "label": "Document confirming the reason (medical report, military summons "
                                         "or childcare document)"},
        {"key": "id_copy", "label": "Copy of your ID card"},
    ],
    "MIL-CERT": [
        {"key": "registration_cert", "label": "Military registration certificate (copy)"},
    ],
    "TRANSFER": [
        {"key": "transcript", "label": "Transcript"},
    ],
    "DORM": [
        {"key": "id_copy", "label": "Copy of your ID card"},
        {"key": "photo", "label": "Photo"},
        {"key": "medical_cert", "label": "Medical certificate"},
    ],
    "DISCOUNT": [
        {"key": "category_proof", "label": "Documents confirming your discount category (family status "
                                           "documents or transcript)"},
    ],
    "ADMISSION": [
        {"key": "id_doc", "label": "ID document"},
        {"key": "school_cert", "label": "School leaving certificate with its supplement"},
        {"key": "unt_cert", "label": "UNT certificate"},
        {"key": "photo", "label": "Photo"},
        {"key": "medical_cert", "label": "Medical certificate"},
    ],
}


# ---------------------------------------------------------------------------
# US11: routing rules. Checked in order of priority (lower first); the first
# rule whose conditions all match decides the department. A rule may test the
# form code, the form category and/or words in the request (comment + text of
# the completed form). If no rule matches, the request goes to DEFAULT_ROUTE.
# One rule per form (priority 50) is added automatically from FORMS.
# ---------------------------------------------------------------------------
DEFAULT_ROUTE = "REG"

ROUTING_RULES = [
    # content rules for the free-form application
    {"name": "General: housing", "priority": 10, "form_code": "GENERAL", "department": "DORM",
     "keywords": ["dormitory", "dorm", "hostel", "room", "общежитие", "комната", "жатақхана"]},
    {"name": "General: payments", "priority": 11, "form_code": "GENERAL", "department": "FIN",
     "keywords": ["tuition", "payment", "pay", "contract", "discount", "refund", "invoice", "оплата",
                  "контракт", "скидка", "возврат", "төлем", "келісімшарт", "жеңілдік"]},
    {"name": "General: military", "priority": 12, "form_code": "GENERAL", "department": "MIL",
     "keywords": ["military", "army", "conscription", "военкомат", "армия", "отсрочка", "әскери"]},
    {"name": "General: exams", "priority": 13, "form_code": "GENERAL", "department": "ACAD",
     "keywords": ["exam", "retake", "grade", "schedule", "syllabus", "экзамен", "пересдача", "оценка",
                  "расписание", "емтихан", "баға", "кесте"]},
    {"name": "General: documents", "priority": 14, "form_code": "GENERAL", "department": "REG",
     "keywords": ["certificate", "transcript", "student id", "справка", "транскрипт", "студенческий",
                  "анықтама"]},
    {"name": "General: admission", "priority": 15, "form_code": "GENERAL", "department": "ADM",
     "keywords": ["admission", "applicant", "enrollment", "поступление", "абитуриент", "түсу", "талапкер"]},
    {"name": "General: IT", "priority": 16, "form_code": "GENERAL", "department": "IT",
     "keywords": ["password", "account", "wifi", "wi-fi", "email", "portal", "пароль", "аккаунт", "құпия сөз"]},
    {"name": "General: study process", "priority": 17, "form_code": "GENERAL", "department": "DEAN",
     "keywords": ["leave", "transfer", "expel", "reinstate", "отпуск", "перевод", "отчисление",
                  "восстановление", "демалыс", "ауысу"]},
    # category fallbacks for forms without an office (priority 90)
    {"name": "Category: academic", "priority": 90, "category": "academic", "department": "DEAN"},
    {"name": "Category: certificates", "priority": 90, "category": "certificates", "department": "REG"},
    {"name": "Category: admission", "priority": 90, "category": "admission", "department": "ADM"},
    {"name": "Category: finance", "priority": 90, "category": "finance", "department": "FIN"},
    {"name": "Category: housing", "priority": 90, "category": "housing", "department": "DORM"},
    {"name": "Category: exams", "priority": 90, "category": "exams", "department": "ACAD"},
    {"name": "Category: military", "priority": 90, "category": "military", "department": "MIL"},
]
