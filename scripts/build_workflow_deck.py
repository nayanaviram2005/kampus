"""Builds docs/KAMPUS_Workflow_Deck.pptx: one workflow diagram per module of the app.

    backend\\.venv\\Scripts\\python.exe scripts\\build_workflow_deck.py

State machines are copied from backend/app/workflows/*.py; module flows follow the features and
request types in backend/app/sections.py. Needs python-pptx.
"""
from __future__ import annotations

from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

OUT = Path(__file__).resolve().parents[1] / "docs" / "KAMPUS_Workflow_Deck.pptx"

BG, PANEL, PANEL2 = "0E0A18", "1A1430", "251C45"
INK, MUTED = "F3EFFF", "A79FC2"
VIOLET, VIOLET_D = "A78BFA", "6D4FD6"
TEAL, AMBER, GREEN, RED = "2DD4BF", "F59E0B", "34D399", "F87171"
FONT = "Segoe UI"


def rgb(h: str) -> RGBColor:
    return RGBColor.from_string(h)


prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
page = {"n": 0}


def new_slide():
    s = prs.slides.add_slide(BLANK)
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = rgb(BG)
    page["n"] += 1
    return s


def text(slide, x, y, w, h, runs, size=14, color=INK, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, shape=None, margin=0.04):
    """Add (or fill) a text frame. `runs` is a string or a list of paragraphs."""
    box = shape or slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    paras = runs if isinstance(runs, list) else [runs]
    for i, p in enumerate(paras):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = align
        if isinstance(p, tuple):
            t, kw = p
        else:
            t, kw = p, {}
        r = para.add_run()
        r.text = t
        r.font.name = FONT
        r.font.size = Pt(kw.get("size", size))
        r.font.bold = kw.get("bold", bold)
        r.font.color.rgb = rgb(kw.get("color", color))
        if i:
            para.space_before = Pt(kw.get("gap", 3))
    return box


def box(slide, x, y, w, h, fill=PANEL, line=None, radius=0.12, dash=False, lw=1.25):
    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.adjustments[0] = radius
    shp.fill.solid()
    shp.fill.fore_color.rgb = rgb(fill)
    if line:
        shp.line.color.rgb = rgb(line)
        shp.line.width = Pt(lw)
        if dash:
            shp.line.dash_style = 4  # dash
    else:
        shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


def arrow(slide, x1, y1, x2, y2, color=VIOLET, dash=False, lw=1.75):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(lw)
    if dash:
        c.line.dash_style = 4
    ln = c.line._get_or_add_ln()
    tail = etree.SubElement(ln, "{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd")
    tail.set("type", "triangle")
    tail.set("w", "med")
    tail.set("len", "med")
    return c


def label(slide, x, y, w, t, color=MUTED, size=10.5, align=PP_ALIGN.CENTER):
    return text(slide, x, y, w, 0.3, t, size=size, color=color, align=align)


def header(slide, title, sub, tag=None):
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.16), prs.slide_height)
    bar.fill.solid(); bar.fill.fore_color.rgb = rgb(VIOLET_D); bar.line.fill.background()
    text(slide, 0.55, 0.32, 10.6, 0.7, title, size=30, bold=True)
    text(slide, 0.57, 0.98, 11, 0.4, sub, size=14.5, color=MUTED)
    if tag:
        t = box(slide, 11.25, 0.42, 1.6, 0.42, fill=PANEL2, line=VIOLET_D, radius=0.5)
        text(slide, 0, 0, 0, 0, tag, size=11, color=VIOLET, bold=True, align=PP_ALIGN.CENTER,
             anchor=MSO_ANCHOR.MIDDLE, shape=t)
    text(slide, 0.55, 7.08, 8, 0.3, "KAMPUS  ·  Campus services, end to end", size=10, color=MUTED)
    text(slide, 12.0, 7.08, 0.8, 0.3, str(page["n"]), size=10, color=MUTED, align=PP_ALIGN.RIGHT)


def actor_color(actor: str) -> str:
    a = actor.lower()
    if a.startswith(("student", "guardian", "rider", "visitor", "alumni", "applicant")):
        return TEAL
    if a.startswith("system"):
        return AMBER
    return VIOLET


def flow(slide, x, y, title, steps, w_total=12.2, node_h=1.28, note=None):
    """A left-to-right row of (actor, what happens) nodes joined by arrows."""
    n = len(steps)
    gap = 0.34
    w = (w_total - gap * (n - 1)) / n
    if title:
        text(slide, x, y - 0.34, 8, 0.3, title, size=12.5, color=VIOLET, bold=True)
    for i, (actor, what) in enumerate(steps):
        nx = x + i * (w + gap)
        col = actor_color(actor)
        box(slide, nx, y, w, node_h, fill=PANEL, line=col)
        strip = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(nx + 0.12), Inches(y + 0.1), Inches(0.36), Inches(0.05))
        strip.fill.solid(); strip.fill.fore_color.rgb = rgb(col); strip.line.fill.background()
        text(slide, nx + 0.06, y + 0.17, w - 0.12, 0.26, actor.upper(), size=9.5, color=col, bold=True)
        text(slide, nx + 0.06, y + 0.43, w - 0.12, node_h - 0.48, what, size=12.5, color=INK)
        if i < n - 1:
            arrow(slide, nx + w + 0.03, y + node_h / 2, nx + w + gap - 0.03, y + node_h / 2)
    if note:
        text(slide, x, y + node_h + 0.07, w_total, 0.3, note, size=11, color=MUTED)


def chips(slide, x, y, w, items, title="Built into this module"):
    text(slide, x, y, w, 0.28, title, size=12, color=VIOLET, bold=True)
    cx, cy = x, y + 0.34
    for it in items:
        cw = 0.17 + 0.083 * len(it)
        if cx + cw > x + w:
            cx, cy = x, cy + 0.42
        c = box(slide, cx, cy, cw, 0.34, fill=PANEL2, line=VIOLET_D, radius=0.5, lw=0.75)
        text(slide, 0, 0, 0, 0, it, size=10.5, color=INK, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, shape=c, margin=0.02)
        cx += cw + 0.1


def rules(slide, x, y, w, h, lines, title="Rules the system enforces"):
    box(slide, x, y, w, h, fill=PANEL, line=None)
    text(slide, x + 0.15, y + 0.08, w - 0.3, 0.28, title, size=12, color=AMBER, bold=True)
    text(slide, x + 0.15, y + 0.4, w - 0.3, h - 0.45, [("•  " + l, {"gap": 4}) for l in lines], size=11.5, color=INK)


def module_slide(num, name, blurb, flows, covers, rule_lines, roles):
    s = new_slide()
    header(s, name, blurb, tag=f"Module {num:02d}")
    ys = [2.05] if len(flows) == 1 else [1.95, 3.7]
    for (title, steps, note), y in zip(flows, ys):
        flow(s, 0.55, y, title, steps, note=note)
    one = len(flows) == 1
    chips(s, 0.55, 4.35 if one else 5.45, 7.0, covers)
    rules(s, 7.85, 4.25 if one else 5.4, 4.9, 1.7 if one else 1.55, rule_lines)
    text(s, 0.55, 6.1 if one else 6.72, 7, 0.3, "Staff roles: " + roles, size=10.5, color=MUTED)
    return s


# ---------------------------------------------------------------- state machines
def sm_node(slide, cx, cy, t, kind="mid", w=1.5, h=0.62):
    col = {"mid": VIOLET, "start": TEAL, "ok": GREEN, "bad": RED}[kind]
    fill = {"mid": PANEL, "start": PANEL2, "ok": "12301F", "bad": "34161B"}[kind]
    b = box(slide, cx - w / 2, cy - h / 2, w, h, fill=fill, line=col, radius=0.3)
    text(slide, 0, 0, 0, 0, t, size=11.5, color=INK, bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, shape=b, margin=0.02)
    return (cx, cy, w, h)


def edge(slide, a, b, t="", side="h", color=VIOLET, dash=False, off=0.0, lx=0.0, ly=0.0):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    if side == "h":
        sgn = 1 if bx > ax else -1
        x1, y1, x2, y2 = ax + sgn * aw / 2, ay + off, bx - sgn * bw / 2, by + off
    else:
        sgn = 1 if by > ay else -1
        x1, y1, x2, y2 = ax + off, ay + sgn * ah / 2, bx + off, by - sgn * bh / 2
    arrow(slide, x1, y1, x2, y2, color=color, dash=dash, lw=1.6)
    if t:
        mx, my = (x1 + x2) / 2 + lx, (y1 + y2) / 2 + ly
        if side == "h":
            w = max(abs(x2 - x1) + 0.1, 0.9)
            text(slide, mx - w / 2, my - 0.46, w, 0.42, t, size=9.5, color=MUTED, align=PP_ALIGN.CENTER,
                 anchor=MSO_ANCHOR.BOTTOM)
        else:
            text(slide, mx + 0.08, my - 0.13, 1.6, 0.26, t, size=9.5, color=MUTED, align=PP_ALIGN.LEFT)


def diag(slide, p1, p2, t="", color=VIOLET, dash=False, lx=0.0, ly=0.0):
    """A free arrow between two points with a label near its middle."""
    arrow(slide, p1[0], p1[1], p2[0], p2[1], color=color, dash=dash, lw=1.6)
    if t:
        text(slide, (p1[0] + p2[0]) / 2 + lx - 0.7, (p1[1] + p2[1]) / 2 + ly - 0.13, 1.4, 0.26, t, size=9.5,
             color=MUTED, align=PP_ALIGN.CENTER)


def machine_slide(num, name, sub, build, side_panel, rule_lines):
    s = new_slide()
    header(s, name, sub, tag=f"Workflow {num}")
    build(s)
    box(s, 9.5, 1.65, 3.3, 4.4, fill=PANEL)
    text(s, 9.65, 1.72, 3.0, 0.3, side_panel[0], size=12, color=AMBER, bold=True)
    text(s, 9.65, 2.08, 3.0, 4.5, [("•  " + l, {"gap": 6}) for l in side_panel[1]] , size=11.5)
    return s


# ---------------------------------------------------------------- the deck
# 1. Title
s = new_slide()
bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.16)); bar.fill.solid()
bar.fill.fore_color.rgb = rgb(VIOLET_D); bar.line.fill.background()
text(s, 0.9, 1.9, 11, 1.1, "KAMPUS", size=60, bold=True)
text(s, 0.95, 3.05, 11, 0.6, "How every module works: a workflow diagram for each", size=26, color=VIOLET)
text(s, 0.95, 3.95, 11, 1.2, [
    "One installation of the app for one college: a phone-first PWA for students, faculty, wardens,",
    "accounts, the exam cell and 15 other staff roles.",
], size=16, color=MUTED)
text(s, 0.95, 6.3, 11, 0.4, "Campus services, end to end", size=13, color=MUTED)

# 2. The app at a glance
s = new_slide()
header(s, "The app at a glance", "21 modules, one shared engine, one permission model", tag="Overview")
mods = [("Examination", "exams"), ("Accounts", "accounts"), ("Admin Office", "admin_office"), ("Placement", "placement"),
        ("Admin-Tech", "admin_tech"), ("Academics", "academics"), ("Hostel", "hostel"), ("Mess", "mess"),
        ("Library", "library"), ("Transport", "transport"), ("Student Affairs", "student_affairs"),
        ("Health Centre", "health"), ("Security and Gate", "security"), ("Maintenance and Estates", "estates"),
        ("Stores and Purchase", "stores"), ("HR and Payroll", "hr"), ("Grievance and Welfare", "welfare"),
        ("Research", "research"), ("Alumni and Convocation", "alumni"), ("Quality and Accreditation", "quality"),
        ("Principal's Office", "principal")]
cols, cw, chh = 3, 4.0, 0.62
for i, (nm, _) in enumerate(mods):
    r, c = divmod(i, cols)
    x, y = 0.55 + c * (cw + 0.1), 1.65 + r * (chh + 0.1)
    b = box(s, x, y, cw, chh, fill=PANEL, line=VIOLET_D, lw=0.75, radius=0.25)
    text(s, 0, 0, 0, 0, f"{i + 1:02d}   {nm}", size=13, color=INK, anchor=MSO_ANCHOR.MIDDLE, shape=b, margin=0.18)
text(s, 0.55, 6.72, 12, 0.3, "Every module is a small, rule-checked flow on the same engine. Teal = student step, violet = staff step, amber = system step.",
     size=11, color=MUTED)

# 3. Architecture and the path of one request
s = new_slide()
header(s, "How one request travels", "Every screen, in every module, follows the same path", tag="Architecture")
steps = [("Student or staff", "Phone or desktop PWA (React). Works offline for reading."),
         ("Nginx", "HTTPS, security headers, rate limits, two API workers."),
         ("RBAC gate", "Route table: unlisted route = refused. Role and scope checked first."),
         ("Workflow engine", "Only allowed moves, by allowed people, with required notes."),
         ("PostgreSQL", "Request, history, audit hash chain, notification outbox, one commit."),
         ("Worker", "Sends SMS and in-app notices; escalates late items; expires old ones.")]
flow(s, 0.55, 2.2, "", steps, node_h=1.55)
rules(s, 0.55, 4.45, 6.0, 2.3, [
    "Passwords hashed; sign-in rate-limited; staff 2FA with recovery codes.",
    "Roles can be lent for up to 30 days and are scoped to a hostel, department or gate.",
    "Every action writes a tamper-evident audit entry.",
], title="Security on every path")
rules(s, 6.75, 4.45, 6.0, 2.3, [
    "Requests carry an SLA; late ones escalate to the next level up to 3 times.",
    "Each decision can require a note, so students always see a reason.",
    "Bulk actions, CSV export and idempotent submits for busy queues.",
], title="Engine behaviour", )

# 4. The workflow engine pattern
s = new_slide()
header(s, "The shared workflow pattern", "The same skeleton runs gate passes, complaints, certificates, money requests, leave and grievances", tag="Engine")


def _engine(s):
    n = {
        "sub": sm_node(s, 1.3, 2.7, "Submitted", "start"),
        "rev": sm_node(s, 3.85, 2.7, "In review"),
        "app": sm_node(s, 6.35, 2.7, "Approved"),
        "done": sm_node(s, 8.5, 2.7, "Done", "ok", w=1.2),
        "need": sm_node(s, 3.85, 4.5, "Needs info"),
        "rej": sm_node(s, 6.35, 4.5, "Rejected", "bad"),
        "wd": sm_node(s, 1.3, 4.5, "Withdrawn", "bad"),
    }
    edge(s, n["sub"], n["rev"], "staff takes it")
    edge(s, n["rev"], n["app"], "approve")
    edge(s, n["app"], n["done"], "complete")
    edge(s, n["rev"], n["need"], "ask", side="v", off=-0.3, lx=-0.6)
    edge(s, n["need"], n["rev"], "student replies", side="v", off=0.3, color=TEAL)
    diag(s, (4.6, 3.0), (5.6, 4.2), "decline + note", color=RED, dash=True, lx=0.35, ly=0.1)
    edge(s, n["sub"], n["wd"], "withdraws", side="v", color=TEAL, dash=True)
    text(s, 0.55, 5.5, 8.8, 0.9, "Each workflow picks its own states and roles from this skeleton, so rules like "
         "\"who may decide\" and \"is a note required\" are data, not scattered code.", size=12.5, color=MUTED)


_engine(s)
box(s, 9.5, 1.65, 3.3, 4.4, fill=PANEL)
text(s, 9.65, 1.72, 3.0, 0.3, "What the engine adds", size=12, color=AMBER, bold=True)
text(s, 9.65, 2.08, 3.0, 4.5, [("•  " + l, {"gap": 6}) for l in [
    "Role and scope checks on every move.",
    "SLA timers per state and automatic escalation.",
    "A notice to the student at each step, with the note.",
    "An immutable history and an audit hash chain.",
    "Duplicate detection (for example the same hostel fault).",
]], size=11.5)

# 5. Gate pass state machine
def _gate(s):
    n = {
        "g": sm_node(s, 1.4, 2.6, "Awaiting guardian", "start", w=1.7),
        "w": sm_node(s, 4.05, 2.6, "Awaiting warden", w=1.7),
        "a": sm_node(s, 6.55, 2.6, "Approved", w=1.3),
        "o": sm_node(s, 8.6, 2.6, "Out", w=1.0),
        "r": sm_node(s, 8.6, 4.4, "Returned", "ok", w=1.2),
        "rej": sm_node(s, 4.05, 4.4, "Rejected", "bad", w=1.3),
        "exp": sm_node(s, 6.55, 4.4, "Expired", "bad", w=1.2),
        "wd": sm_node(s, 1.4, 4.4, "Withdrawn", "bad", w=1.3),
    }
    edge(s, n["g"], n["w"], "guardian OK")
    edge(s, n["w"], n["a"], "warden OK")
    edge(s, n["a"], n["o"], "scans out")
    edge(s, n["o"], n["r"], "scans in", side="v")
    edge(s, n["w"], n["rej"], "reject + note", side="v", color=RED, dash=True)
    edge(s, n["a"], n["exp"], "window passed", side="v", color=AMBER, dash=True)
    edge(s, n["g"], n["wd"], "withdraws", side="v", color=TEAL, dash=True)
    text(s, 0.55, 5.2, 8.8, 1.5, [
        ("Day-outs start at Awaiting warden. Night-outs and home-leave start at Awaiting guardian: the guardian gets an SMS link "
         "and can approve or decline without an account.", {}),
        ("A warden can override a silent guardian with a note. A student on suspension cannot request a pass.", {"gap": 6}),
    ], size=12.5, color=MUTED)


machine_slide(1, "Gate pass", "Hostel, security and the guardian in one chain", _gate,
              ("Timing and checks", [
                  "Warden has 6 h to decide; guardian 12 h.",
                  "Late items escalate every 2 h, up to 3 times.",
                  "Approval creates a signed QR the guard scans.",
                  "Out and back are both logged by the guard.",
                  "Unused passes expire by themselves.",
                  "A student under an active suspension is refused a pass.",
              ]), [])

# 6. Complaint
def _complaint(s):
    n = {
        "s": sm_node(s, 1.3, 2.6, "Submitted", "start"),
        "as": sm_node(s, 3.75, 2.6, "Assigned"),
        "ip": sm_node(s, 6.2, 2.6, "In progress"),
        "rs": sm_node(s, 8.55, 2.6, "Resolved", w=1.3),
        "cl": sm_node(s, 8.55, 4.4, "Closed", "ok", w=1.3),
        "ro": sm_node(s, 5.9, 4.4, "Reopened"),
        "rej": sm_node(s, 1.3, 4.4, "Rejected", "bad"),
        "wd": sm_node(s, 3.75, 4.4, "Withdrawn", "bad"),
    }
    edge(s, n["s"], n["as"], "manager assigns")
    edge(s, n["as"], n["ip"], "assignee starts")
    edge(s, n["ip"], n["rs"], "resolve + note")
    edge(s, n["rs"], n["cl"], "confirms", side="v", color=TEAL)
    diag(s, (8.2, 2.91), (6.45, 4.1), "not fixed", color=TEAL, dash=True, lx=0.5, ly=-0.3)
    diag(s, (5.4, 4.1), (4.3, 2.95), "back to assigned", color=VIOLET, dash=True, lx=-0.2, ly=0.35)
    edge(s, n["s"], n["rej"], "reject + note", side="v", color=RED, dash=True)
    edge(s, n["as"], n["wd"], "withdraw", side="v", color=TEAL, dash=True)
    text(s, 0.55, 5.2, 8.8, 1.5, "Reopened goes back to Assigned. If the student never answers, a resolved complaint closes itself. "
         "A second student reporting the same fault is added to the open ticket instead of creating a new one.", size=12.5, color=MUTED)


machine_slide(2, "Complaints and repairs", "Hostel, estates and every \"something is broken\" report", _complaint,
              ("Why it holds up", [
                  "Up to 3 photos, with location data stripped.",
                  "Same fault, same place: roommates join one ticket (\"N students reported this\").",
                  "Only the managing role of that area can assign.",
                  "Resolving needs a note the student can read.",
                  "Ageing and median time-to-fix feed the staff dashboard.",
              ]), [])

# 7. Certificate
def _cert(s):
    n = {
        "s": sm_node(s, 1.3, 2.6, "Submitted", "start"),
        "r": sm_node(s, 3.85, 2.6, "In review"),
        "sg": sm_node(s, 6.6, 2.6, "Awaiting signature", w=1.8),
        "i": sm_node(s, 8.7, 2.6, "Issued", "ok", w=1.0),
        "ni": sm_node(s, 3.85, 4.4, "Needs info"),
        "rej": sm_node(s, 6.6, 4.4, "Rejected", "bad", w=1.4),
        "wd": sm_node(s, 1.3, 4.4, "Withdrawn", "bad"),
    }
    edge(s, n["s"], n["r"], "clerk takes it")
    edge(s, n["r"], n["sg"], "send for signature")
    edge(s, n["sg"], n["i"], "principal signs")
    edge(s, n["r"], n["ni"], "ask", side="v", off=-0.3, lx=-0.6)
    edge(s, n["ni"], n["r"], "reply", side="v", off=0.3, color=TEAL)
    diag(s, (4.6, 2.95), (5.9, 4.1), "reject + note", color=RED, dash=True, lx=0.45, ly=-0.1)
    edge(s, n["s"], n["wd"], "withdraw", side="v", color=TEAL, dash=True)
    text(s, 0.55, 5.2, 8.8, 1.5, "Simple letters can skip signature (\"issue direct\"). The no-dues certificate is refused while any "
         "fee, library fine, disciplinary fine or back-exam fee is unpaid.", size=12.5, color=MUTED)


machine_slide(3, "Certificates and letters", "Bonafide, no-dues, character, migration and the rest", _cert,
              ("Checks before issue", [
                  "No-dues recomputes dues at issue time.",
                  "Only senior roles (HOD, accounts, principal) can sign.",
                  "Simple letters can be issued directly by the clerk.",
                  "Each step tells the student, with the note.",
              ]), [])

# 8. Money request
def _fin(s):
    n = {
        "s": sm_node(s, 1.3, 2.6, "Submitted", "start"),
        "r": sm_node(s, 3.85, 2.6, "In review"),
        "a": sm_node(s, 6.3, 2.6, "Approved"),
        "st": sm_node(s, 8.5, 2.6, "Settled", "ok", w=1.3),
        "ni": sm_node(s, 3.85, 4.4, "Needs info"),
        "rej": sm_node(s, 6.3, 4.4, "Rejected", "bad"),
    }
    edge(s, n["s"], n["r"], "accounts takes it")
    edge(s, n["r"], n["a"], "approve")
    edge(s, n["a"], n["st"], "pay or credit")
    edge(s, n["r"], n["ni"], "ask", side="v", off=-0.3, lx=-0.6)
    edge(s, n["ni"], n["r"], "reply", side="v", off=0.3, color=TEAL)
    diag(s, (4.6, 2.95), (5.6, 4.1), "reject", color=RED, dash=True, lx=0.35, ly=-0.1)
    text(s, 0.55, 5.2, 8.8, 1.5, "Refunds, waivers, scholarships credit and payment disputes use this chain. A dispute can be settled "
         "straight from review. Receipts can be reversed only with a written reason.", size=12.5, color=MUTED)


machine_slide(4, "Money requests", "Refunds, waivers, disputes and extensions through Accounts", _fin,
              ("Money rules", [
                  "Only Accounts and the top roles move money states.",
                  "More time to pay: once per due, at most 30 days.",
                  "Daybook totals are by payment mode and by day.",
                  "The payment gateway is simulated until a real one is connected.",
              ]), [])

# 9. Leave and grievance (two small machines)
s = new_slide()
header(s, "Leave and private grievances", "Two shorter chains on the same engine", tag="Workflow 5")
text(s, 0.55, 1.5, 6, 0.3, "Leave (students and staff)", size=13, color=VIOLET, bold=True)
a = sm_node(s, 1.35, 2.9, "Submitted", "start"); b = sm_node(s, 4.6, 2.35, "Approved", "ok", w=1.4)
c = sm_node(s, 4.6, 3.45, "Rejected", "bad", w=1.4); d = sm_node(s, 4.6, 4.35, "Withdrawn", "bad", w=1.4)
diag(s, (2.1, 2.75), (3.9, 2.4), "decider approves", lx=0.0, ly=-0.25)
diag(s, (2.1, 3.0), (3.9, 3.4), "reject + note", color=RED, dash=True, lx=-0.1, ly=0.28)
diag(s, (1.6, 3.22), (3.9, 4.3), "student withdraws", color=TEAL, dash=True, lx=-0.35, ly=0.45)
text(s, 0.55, 4.85, 6.0, 0.5, "The decider is the proctor or HOD for students. Approved staff leave updates the balance and the "
     "\"who is away\" list that drives substitute cover.", size=11, color=MUTED)
text(s, 6.95, 1.5, 6, 0.3, "Grievance (private)", size=13, color=VIOLET, bold=True)
g1 = sm_node(s, 7.75, 2.9, "Submitted", "start", w=1.4); g2 = sm_node(s, 10.0, 2.9, "In review", w=1.3)
g3 = sm_node(s, 12.1, 2.35, "Resolved", "ok", w=1.3); g4 = sm_node(s, 12.1, 3.45, "Dismissed", "bad", w=1.3)
g5 = sm_node(s, 10.0, 4.5, "Needs info", w=1.3)
edge(s, g1, g2, "handler takes")
diag(s, (10.65, 2.75), (11.45, 2.4), "resolve", lx=0.0, ly=-0.25)
diag(s, (10.65, 3.05), (11.45, 3.4), "dismiss", color=RED, dash=True, lx=-0.05, ly=0.28)
edge(s, g2, g5, "ask", side="v", off=-0.25, lx=-0.55); edge(s, g5, g2, "reply", side="v", off=0.25, color=TEAL)
text(s, 6.95, 4.85, 5.9, 0.5, "Only grievance handlers can read these. Resolving or dismissing needs a note the student reads.", size=11, color=MUTED)
rules(s, 0.55, 5.5, 12.25, 1.4, [
    "Leave and grievance share the engine's history, notices and audit chain with every other workflow.",
    "Counselling notes are separate again: only the counsellor reads them. The student is told a follow-up is set, never what was written.",
])

# ------------------------------------------------------------ module slides
M = {}
T, S, A = "Student", "System", "Staff"

module_slide(1, "Examination", "Backs, rechecks, hall tickets, results", [
    ("Back paper or recheck", [(T, "Applies for a back paper or a recheck"), ("Accounts", "Fee raised and paid"),
                               ("Exam cell", "Adds to schedule or sends for recheck"), ("Exam cell", "Enters the new marks, with a reason"),
                               (T, "Sees the updated result, notified")], "Every marks change is audited with the old and new value."),
], ["Exams and hall tickets", "Results", "Back papers", "Rechecks", "Exam schedules", "Seating and duties", "My invigilation duties",
    "Duplicate marksheet", "Grace marks"],
    ["Marks changes are recorded in the audit trail.", "Grace marks of 1 to 5 can clear a backlog when enough.", "Unpaid back-exam fees block no-dues."], "exam cell, faculty, admin")

module_slide(2, "Accounts", "Every payment, receipt and refund", [
    ("Paying a fee", [("Accounts", "Dues and rates are posted"), (T, "Sees what is due on the home screen"), (T, "Pays online or at the counter"),
                      ("System", "Receipt issued and daybook updated"), ("Accounts", "Reconciles daybook by mode")],
     None),
    ("Something wrong", [(T, "Raises a refund, waiver or dispute"), ("Accounts", "Reviews, may ask for info"), ("Accounts", "Approves or rejects"),
                         ("Accounts", "Settles or credits")], None),
], ["Fees and receipts", "Things to pay", "Money requests", "Charges and rates", "More time to pay"],
    ["Receipts reverse only with a written reason.", "Fee extension once per due, up to 30 days.", "Only accounts roles move money states."], "accounts, clerk, admin")

module_slide(3, "Admin Office", "ID cards, scholarships, certificates", [
    ("Any service request", [(T, "Picks a request type and answers its questions"), (T, "Pays the fee if there is one (for example Rs 100)"),
                             ("Office", "Waiting queue, bulk select"), ("Office", "Verifies, may ask the student"),
                             ("Office", "Completes or declines with a note"), (T, "Notified with the reason")], "Download the whole queue as CSV."),
], ["Certificates", "Public enquiries", "Admissions pipeline", "ID card", "Scholarship", "Fee waiver", "Migration certificate",
    "Caste or income check", "Readmission", "Local guardian"],
    ["Fees are charged before the request reaches the office.", "Bulk complete or decline, decline needs a message.", "Admissions move from enquiry to joining."], "clerk, admin, principal")

module_slide(4, "Placement", "Drives, internships, queries", [
    ("A recruitment drive", [("Placement", "Posts a drive with eligibility"), (T, "Sees it if eligible, applies"), ("Placement", "Shortlists and records rounds"),
                             ("Placement", "Records offers"), (T, "Sees offer and status")], "Statistics roll up for the college."),
], ["Drives and internships", "My placement profile", "Offers and statistics", "Ask Placement", "Internship NOC"],
    ["Only the placement role manages drives and offers.", "Each decision keeps a note and an audit entry.", "An internship letter goes through the request chain."], "placement officer, admin")

module_slide(5, "Admin-Tech", "Accounts, access and the system itself", [
    ("Access", [("Admin", "Assigns a role and its scope"), ("System", "RBAC applies at once on every endpoint"),
                ("Faculty", "Lends a role for up to 30 days"), ("System", "Loan lapses by itself")], None),
    ("Data care", [("Admin", "Runs duplicate-student check"), ("Admin", "Reviews same name and date of birth"),
                   ("Tech admin", "Fixes or merges"), ("System", "Audit entry written")], None),
], ["Roles and access", "Data and privacy", "System", "Duplicate students", "Colleges", "Login help"],
    ["Admin and principal roles can never be lent.", "Every lookup of a sensitive record is logged.", "Super admin sees a counts-only college rollup."], "admin, tech admin, super admin")

module_slide(6, "Academics", "Classes, attendance, marks, leave", [
    ("A teaching day", [("Faculty", "Opens My day and marks attendance"), ("Faculty", "Enters marks and assignments"),
                        ("System", "Shortage and backlog flagged"), (T, "Sees attendance, marks and timetable")], None),
    ("When a teacher is away", [("Faculty", "Applies for leave"), ("HOD", "Approves"), ("Cover desk", "Picks a free substitute"),
                                ("System", "Substitute and students notified")], None),
], ["My day", "Attendance", "Marks", "Timetable", "Electives", "Project or thesis", "Substitute teachers", "Lab slots", "Assignments",
    "Leave", "Calendar"],
    ["Staff act only through their own roles and scope.", "The cover list shows who is free that period.", "Approved staff leave drives the who-is-away list."], "faculty, HOD, proctor, clerk")

module_slide(7, "Hostel", "Rooms, night-outs, vacation stay", [
    ("Living in hostel", [("Warden", "Allots a room"), (T, "Sees room and roommates"), (T, "Asks for a gate pass"),
                          ("Warden", "Decides, guardian involved at night"), (T, "Asks to stay during vacation")], "Gate pass states are on workflow slide 1."),
], ["My room", "Gate pass", "Vacation stay", "Complaints", "Guardian approvals"],
    ["The warden sees only their own hostel.", "A silent guardian can be overridden with a note.", "Bulk approve for many passes at once."], "warden")

module_slide(8, "Mess", "Menu, feedback, rebate", [
    ("Daily mess", [("Mess", "Publishes the weekly menu"), (T, "Sees today's menu"), (T, "Rates the meal"),
                    ("Mess", "Reads the feedback summary"), ("Accounts", "Credits any approved rebate")], None),
], ["Menu", "Feedback", "Rebate"],
    ["Only the mess role manages the menu.", "A rebate is a money request that accounts settles.", "Each decision keeps a note and an audit entry."], "mess manager, accounts")

module_slide(9, "Library", "Books, fines, suggestions", [
    ("Borrowing", [(T, "Searches and asks for a book"), ("Librarian", "Issues it"), (T, "Returns"),
                   ("System", "Computes a late fine"), ("Accounts", "Collects the fine")], "Suggestions and inter-library loans use the request chain."),
], ["Library", "Suggest a book", "Inter-library loan", "Fines"],
    ["An unpaid fine blocks no-dues.", "Only the librarian role issues and returns.", "Suggestions and loans are tracked to a decision."], "librarian")

module_slide(10, "Transport", "Routes, bus pass, parking", [
    ("Bus pass", [(T, "Applies for a bus pass"), (T, "Pays the fee"), ("Transport", "Verifies and issues"), (T, "Carries the pass")], None),
    ("On the road", [("Driver", "Posts \"running late\" with minutes"), ("System", "Riders on that route are notified")], None),
], ["Transport", "Bus pass", "Parking permit", "Routes", "Delay notices"],
    ["Delay notices go to the riders of that route.", "A bus pass fee is charged before issue.", "Each decision keeps a note and an audit entry."], "transport officer")

module_slide(11, "Student Affairs", "Clubs, sports, NSS and NCC", [
    ("Club budget or election", [(T, "Club leader raises a request"), ("Affairs", "Reviews and may ask for info"),
                                 ("Affairs", "Approves or declines with a note"), (T, "Members see the outcome")], None),
    ("Hours certificate", [(T, "Logs NSS or NCC hours"), ("Affairs", "Verifies"), ("Office", "Issues a certificate")], None),
], ["Clubs", "NSS, NCC and sports", "Club budget", "Sports ground", "Hours certificate"],
    ["Club requests come from the club leader.", "A budget request is tracked to a decision with a note.", "Each decision is audited."], "student affairs")

module_slide(12, "Health Centre", "Appointments and medical help", [
    ("A visit", [(T, "Books a slot"), ("Health", "Confirms or reschedules"), ("Health", "Records the visit"), (T, "Gets a follow-up reminder")], None),
    ("In an emergency", [(T, "Presses SOS"), ("System", "Alerts warden, proctor, health centre"),
                         ("Responder", "Sees the local guardian's number"), ("Responder", "Resolves with a note")], None),
], ["Appointments", "Ask the health centre", "SOS", "Local guardian"],
    ["Local guardian details are shown only to responders.", "Health staff act only through their own role.", "Each decision keeps a note and an audit entry."], "health centre, warden, proctor")

module_slide(13, "Security and Gate", "Gate pass, visitors, SOS", [
    ("At the gate", [("Guard", "Scans the pass QR"), ("System", "Checks it is valid and in window"), ("Guard", "Logs exit or entry"),
                     ("System", "Late return raises an alert")], None),
    ("Visitors and incidents", [("Guard", "Registers a visitor or contractor"), ("Guard", "Logs an incident"),
                                ("Security", "Reviews the incident register"), ("Student", "Lost and found match")], None),
], ["Visitors", "Safety and help", "Lost and found", "Incident register", "Contractor pass", "Gate scan"],
    ["A pass must be approved and inside its window.", "Guards act through the gate role only.", "Every scan is timestamped and audited."], "guard, security officer")

module_slide(14, "Maintenance and Estates", "Repairs, room and hall booking", [
    ("A repair", [(T, "Reports a fault with photos"), ("Estates", "Assigns a technician"), ("Technician", "Starts the job"),
                  ("Technician", "Resolves with a note"), (T, "Confirms or reopens")], "Complaint states are on workflow slide 2."),
    ("Booking a hall or lab", [(T, "Asks for a venue and time"), ("Venue desk", "Checks for clashes"), ("Venue desk", "Confirms")], None),
], ["Book a hall or lab", "Venue desk", "Complaints", "Upkeep schedule", "Repair", "Vehicle request"],
    ["Venue requests go through the venue desk.", "Upkeep tasks follow a schedule.", "Only the managing role assigns work."], "estates officer, venue desk")

module_slide(15, "Stores and Purchase", "Requisitions, stock, vendors", [
    ("From need to payment", [(T + " / dept", "Raises a requisition"), ("Stores", "Issues from stock, or opens a tender"),
                              ("Stores", "Adds at least 2 quotes over Rs 25,000"), ("Principal / Accounts", "Awards, budget checked, PO created"),
                              ("Stores", "Marks goods received"), ("Accounts", "Pays against a matching invoice")], None),
], ["Stock and assets", "Vendors, tenders and budgets", "Purchase orders", "Requisition", "Issue from stock"],
    ["Spend over Rs 25,000 must be a tender.", "A dearer quote needs a stated reason.", "The person who received goods cannot pay for them.",
     "Cancelling an unreceived order returns the budget."], "stores officer, accounts, principal")

module_slide(16, "HR and Payroll", "Staff leave, service book, payroll", [
    ("Everyday HR", [("HR", "Enters monthly payslips"), ("Staff", "Reads payslip, can query it"), ("Staff", "Applies for leave"),
                     ("Decider", "Approves"), ("System", "Balance and who-is-away update")], None),
    ("When someone leaves", [("HR", "Picks the person and sees open items"), ("HR", "Names who takes over"),
                             ("System", "Open work moves; sessions end; role loans revoked"), ("System", "Account closed, audited")], None),
], ["My appraisal", "My service book", "My payslips", "Enter payslips", "Staff service books", "Staff leaving", "Leave balance", "Who is away"],
    ["Nobody can offboard themselves.", "The system lists classes and projects still needing a person.", "Payslips are visible to the owner and HR only."], "HR officer, principal, admin")

module_slide(17, "Grievance and Welfare", "Grievances, counselling, accessibility", [
    ("A private report", [(T, "Reports privately"), ("Handler", "Takes it, may ask for info"), ("Handler", "Resolves or dismisses with a note"),
                          (T, "Reads the outcome")], None),
    ("Counselling and discipline", [("Counsellor", "Records a private note, sets a follow-up"), ("System", "Student is told only \"follow-up set\""),
                                    ("Officer", "Records a warning, fine or suspension"), (T, "Appeals; a different officer decides")], None),
], ["Report privately", "Student forum", "Support plans", "Counselling follow-ups", "Notices", "Accessibility support", "Discipline appeal"],
    ["Counselling notes are read only by counsellors.", "The recorder of an action cannot decide its appeal.", "A fine becomes a charge and blocks no-dues until paid."], "grievance cell, counsellor, principal")

module_slide(18, "Research", "Projects, publications, grants", [
    ("A claim", [("Faculty", "Records a publication or project"), ("Faculty", "Submits a grant or conference claim"),
                 ("Research", "Reviews, may ask for info"), ("Research", "Approves"), ("Accounts", "Settles if money is due")], None),
], ["Publications", "Grant or project claim", "Conference or training approval"],
    ["Faculty act on their own claims.", "Approvals keep the reviewer's note.", "Each decision is audited."], "research cell, faculty")

module_slide(19, "Alumni and Convocation", "Alumni, degrees, convocation", [
    ("Staying connected", [("Alumni", "Registers"), ("Alumni cell", "Verifies against college records"), ("Alumni", "Asks for a mentor"),
                           ("Alumni cell", "Matches a mentor"), ("Student", "Meets their mentor")], None),
    ("Convocation", [("Graduate", "Registers for convocation"), ("Alumni cell", "Checks degree and dues"), ("Alumni cell", "Lists them"),
                     ("Graduate", "Gets the date and slot")], None),
], ["Alumni registration", "Mentors", "Convocation"],
    ["Only the alumni cell manages registrations.", "Mentor matches are recorded.", "Each decision keeps a note and an audit entry."], "alumni cell")

module_slide(20, "Accreditation and Quality", "NAAC, NBA, feedback reports", [
    ("Evidence for accreditation", [(T, "Submits course feedback"), ("System", "Aggregates by course and teacher"),
                                    ("Faculty", "Submits course file or workload sheet"), ("Quality cell", "Reviews files"),
                                    ("Quality cell", "Exports NAAC and NBA reports")], None),
], ["Course feedback", "Course file", "Workload sheet", "Reports"],
    ["Only the quality role reviews files.", "Reports come from the data already in the app.", "Each decision keeps a note and an audit entry."], "quality cell, HOD, principal")

module_slide(21, "Principal's Office", "Signing and approvals", [
    ("Signing", [("Clerk", "Sends a document for signature"), ("Principal", "Sees it in the signing queue"),
                 ("Principal", "Signs or sends back with a note"), ("System", "Issued; student notified")], None),
    ("Oversight", [("Principal", "Opens the overview dashboard"), ("Principal", "Sees open items, ageing, college rollup"),
                   ("Principal", "Decides escalations")], None),
], ["Overview", "Signing", "Escalations"],
    ["Only senior roles may sign a certificate.", "Each signature is recorded with time and name.", "Late items escalate up to three times."], "principal, vice principal")

# Closing
s = new_slide()
header(s, "One engine, twenty-one modules", "What holds all of it together", tag="Summary")
for i, (t, d) in enumerate([
    ("Deny by default", "Every route is listed in a policy table. Anything unlisted is refused, and each role is scoped."),
    ("Everything is traceable", "State history, an audit hash chain, and a note on each decision that the student can read."),
    ("Built to stay up", "SLA timers, escalation, idempotent submits, encrypted backups and a tested restore path."),
    ("Ready to scale out", "One installation per college, with a university rollup; real SMS and payments plug in at one seam."),
]):
    x = 0.55 + (i % 2) * 6.2
    y = 1.8 + (i // 2) * 2.2
    box(s, x, y, 6.0, 2.0, fill=PANEL, line=VIOLET_D, lw=0.75)
    text(s, x + 0.25, y + 0.2, 5.5, 0.4, t, size=18, bold=True, color=VIOLET)
    text(s, x + 0.25, y + 0.75, 5.5, 1.1, d, size=13.5)
text(s, 0.55, 6.35, 12, 0.5, "Tested with 331 automated tests. Real SMS, payments, letterhead and Odia are the pieces that need outside parties.",
     size=12, color=MUTED)

prs.save(OUT)
print("saved", OUT, "slides:", len(prs.slides))
