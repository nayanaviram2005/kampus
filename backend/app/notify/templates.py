# ruff: noqa: E501
"""Message templates, one text per language. Odia texts should be reviewed by a native speaker
before real use; English is the fallback whenever a language is missing."""

_TEMPLATES: dict[str, dict[str, str]] = {}


def register(key: str, **texts: str) -> None:
    if "en" not in texts:
        raise ValueError(f"template '{key}' needs an English text")
    _TEMPLATES[key] = texts


STATUS_LABELS: dict[str, dict[str, str]] = {
    "dismissed": {"en": "closed without action"},
    "submitted": {"en": "submitted", "or": "ଦାଖଲ ହୋଇଛି"},
    "assigned": {"en": "assigned to staff", "or": "କର୍ମଚାରୀଙ୍କୁ ଦିଆଯାଇଛି"},
    "in_progress": {"en": "work in progress", "or": "କାମ ଚାଲିଛି"},
    "resolved": {"en": "resolved, please confirm", "or": "ସମାଧାନ ହୋଇଛି, ଦୟାକରି ନିଶ୍ଚିତ କରନ୍ତୁ"},
    "closed": {"en": "closed", "or": "ବନ୍ଦ ହୋଇଛି"},
    "reopened": {"en": "reopened", "or": "ପୁନଃ ଖୋଲାଯାଇଛି"},
    "rejected": {"en": "rejected", "or": "ପ୍ରତ୍ୟାଖ୍ୟାତ"},
    "withdrawn": {"en": "withdrawn", "or": "ପ୍ରତ୍ୟାହୃତ"},
    "awaiting_guardian": {
        "en": "waiting for your guardian's approval",
        "or": "ଅଭିଭାବକଙ୍କ ଅନୁମତି ଅପେକ୍ଷାରେ",
    },
    "awaiting_warden": {
        "en": "waiting for the warden's approval",
        "or": "ୱାର୍ଡେନଙ୍କ ଅନୁମୋଦନ ଅପେକ୍ଷାରେ",
    },
    "approved": {"en": "approved", "or": "ଅନୁମୋଦିତ"},
    "out": {"en": "you are out of campus", "or": "ଆପଣ କ୍ୟାମ୍ପସ ବାହାରେ ଅଛନ୍ତି"},
    "returned": {"en": "returned", "or": "ଫେରିଛନ୍ତି"},
    "expired": {"en": "expired unused", "or": "ବ୍ୟବହାର ନହୋଇ ମିଆଦ ଶେଷ"},
    "in_review": {"en": "being reviewed", "or": "ସମୀକ୍ଷା ଚାଲିଛି"},
    "awaiting_signature": {"en": "waiting for signature", "or": "ସ୍ବାକ୍ଷର ଅପେକ୍ଷାରେ"},
    "needs_info": {
        "en": "more information needed from you",
        "or": "ଆପଣଙ୍କଠାରୁ ଅଧିକ ସୂଚନା ଆବଶ୍ୟକ",
    },
    "issued": {"en": "issued, you can download it", "or": "ଜାରି ହୋଇଛି, ଆପଣ ଡାଉନଲୋଡ୍ କରିପାରିବେ"},
    "revoked": {"en": "revoked", "or": "ବାତିଲ୍ ହୋଇଛି"},
    "settled": {"en": "settled", "or": "ସମାଧାନ ହୋଇଛି"},
    "awaiting_principal": {"en": "waiting for the principal's signature"},
}

TYPE_LABELS: dict[str, dict[str, str]] = {
    "day_out": {"en": "day-out", "or": "ଦିନିକିଆ ବାହାରକୁ ଯିବା"},
    "night_out": {"en": "night-out", "or": "ରାତି ବାହାରେ ରହିବା"},
    "home_leave": {"en": "home-leave", "or": "ଘରକୁ ଛୁଟି"},
    "emergency": {"en": "emergency", "or": "ଜରୁରୀକାଳୀନ"},
}


def render(key: str, language: str, params: dict) -> str:
    """Raises KeyError for an unknown template or a missing parameter: a bug, not a retry.
    A `status_key` parameter is turned into a `status` label in the reader's language."""
    texts = _TEMPLATES[key]
    values = dict(params)
    if "status_key" in values:
        labels = STATUS_LABELS[values["status_key"]]
        values["status"] = labels.get(language, labels["en"])
    if "type_key" in values:
        labels = TYPE_LABELS[values["type_key"]]
        values["type"] = labels.get(language, labels["en"])
    return texts.get(language, texts["en"]).format_map(values)


def exists(key: str) -> bool:
    return key in _TEMPLATES


register(
    "request.created",
    en="Your request {reference} has been received.",
    **{"or": "ଆପଣଙ୍କ ଅନୁରୋଧ {reference} ଗ୍ରହଣ କରାଯାଇଛି।"},
)
register(
    "request.updated",
    en="Request {reference} is now: {status}.",
    **{"or": "ଅନୁରୋଧ {reference} ର ସ୍ଥିତି: {status}।"},
)
register(
    "request.escalated",
    en="Request {reference} is overdue and has been escalated.",
    **{"or": "ଅନୁରୋଧ {reference} ସମୟସୀମା ପାର କରିଛି ଏବଂ ଉପରସ୍ତରକୁ ପଠାଯାଇଛି।"},
)
register(
    "complaint.assigned",
    en="Complaint {reference} ({category}) at {place} is assigned to you.",
    **{"or": "ଅଭିଯୋଗ {reference} ({category}) {place} ଆପଣଙ୍କୁ ଦିଆଯାଇଛି।"},
)
register(
    "complaint.new",
    en="New complaint {reference} ({category}) at {place}.",
    **{"or": "ନୂଆ ଅଭିଯୋଗ {reference} ({category}) {place}।"},
)
register(
    "gatepass.guardian_ask",
    en="{student} asks for a {type} pass to {destination}, {window}. Approve or decline: {link}",
    **{"or": "{student} {destination} ଯିବା ପାଇଁ {type} ପାସ୍ ମାଗିଛନ୍ତି, {window}। ଅନୁମତି ଦିଅନ୍ତୁ: {link}"},
)
register(
    "gatepass.new",
    en="New gate pass request {reference} from {student} ({type}).",
    **{"or": "{student} ଙ୍କ ନୂଆ ଗେଟ୍ ପାସ୍ ଅନୁରୋଧ {reference} ({type})।"},
)
register(
    "gatepass.left",
    en="{student} left the campus at {time} (pass {reference}).",
    **{"or": "{student} {time} ବେଳେ କ୍ୟାମ୍ପସରୁ ବାହାରିଛନ୍ତି (ପାସ୍ {reference})।"},
)
register(
    "gatepass.back",
    en="{student} is back on campus at {time} (pass {reference}).",
    **{"or": "{student} {time} ବେଳେ କ୍ୟାମ୍ପସକୁ ଫେରିଛନ୍ତି (ପାସ୍ {reference})।"},
)
register(
    "gatepass.overdue",
    en="{student} has not returned by the time on pass {reference}.",
    **{"or": "{student} ପାସ୍ {reference} ର ସମୟରେ ଫେରିନାହାଁନ୍ତି।"},
)
register(
    "notice.new",
    en="New notice: {title}",
    **{"or": "ନୂଆ ବିଜ୍ଞପ୍ତି: {title}"},
)
register(
    "notice.reminder",
    en="Reminder, you have not read this notice yet: {title}",
    **{"or": "ମନେପକାଇଦେଉଛୁ, ଆପଣ ଏହି ବିଜ୍ଞପ୍ତି ପଢ଼ିନାହାଁନ୍ତି: {title}"},
)


# ---- fees, queue, scholarships (English; Odia to be reviewed with the other texts) ----
register("payment.received", en="Payment of Rs {amount} received for {head}. Receipt {receipt}.")
register("payment.reversed", en="Receipt {receipt} (Rs {amount}) was reversed by accounts.")
register("queue.called", en="Token {number} at the {purpose} counter: please go there now.")
register("queue.soon", en="Your token {number} at the {purpose} counter is {ahead} places away.")
register("scholarship.update", en="Scholarship {scheme}: {status}. {note}")
register("finance.update", en="Your request {reference} is now: {status}.")
register("transport.delay", en="Bus {route}: {note} (delay about {minutes} min).")
register("grievance.update", en="Your private report {reference} is now: {status}.")
register("forum.escalated", en="A forum post has {votes} votes and needs a reply: {title}")
register("forum.reply", en="The college replied to your forum post: {title}")
register("forum.hidden", en="Your forum post was hidden by a moderator: {reason}")
register("sos.alert", en="SOS from {student} ({kind}) at {place}. {note}")
register("sos.ack", en="Help is on the way: {by} has seen your alert.")
register("rollcall.absent", en="{student} missed tonight's roll call and has no pass.")
register("visitor.arrived", en="Your visitor {name} has arrived at the gate.")
register("privacy.request", en="{student} asked for their data to be {what} ({reference}).")


register(
    "attendance.low",
    en="Your attendance in {subject} is {percent}%, below the 75% minimum. Please attend.",
)
register("marks.published", en="{component} marks for {subject} are now published.")
register("marks.corrected", en="Your {component} marks for {subject} were corrected. Please check.")
register(
    "club.leader", en="You are now a leader of {club} and can post announcements and openings."
)
register("club.post", en="{club}: {title}")
register("club.decision", en='{club}: your sign-up for "{title}" is {result}.')
register("class.notice", en="{subject}: {title}")
register("leave.new", en="New leave request {reference} from {student} for {days} day(s).")
register(
    "exam.open", en="Registration is open for {exam}. Register in the app to get your hall ticket."
)
register("exam.allowed", en="You have been allowed to sit {exam}. Your hall ticket is ready.")
register("assignment.new", en="New assignment in {subject}: {title}")
register("assignment.graded", en="Your assignment {title} was marked: {marks} out of {max}.")
register("mess.rebate", en="Your mess rebate request was {status}. Amount: Rs {amount}.")
register(
    "library.hold_ready", en="The book you reserved is back: {title}. Collect it from the library."
)
register(
    "lostfound.claim", en="Someone has claimed the item you posted: {title}. Check Lost and found."
)
register("placement.new", en="New {kind} from {company}: {title}")
register("placement.decision", en="{company}: your application is {result}.")

register("exam.back_confirmed", en="Your back-paper registration for {window} is confirmed ({count} subjects).")
register("exam.recheck_paid", en="Payment received. Your recheck request for {count} subjects is with the Examination section.")
register("exam.recheck_done", en="Recheck of {code} is done: marks {outcome}. See Exams.")
register("exam.copy_ready", en="The photocopy of your {code} answer script is ready to collect from the Examination section.")
register("section.update", en="{what}: {status}. {note}")
