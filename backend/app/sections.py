# ruff: noqa: E501
"""The college's work units as sections, and what each one offers.

A section owns its staff, its queue and its requests. The student's pages link to the section that
owns a thing (anything involving money goes to Accounts), and a section hands money matters to
Accounts through a charge and gets the student back when it is paid.

`SECTIONS` lists the sections and their pages. `CATALOG` lists the requests a student can make to
a section; each is a small form, so a new kind of request is one entry here and nothing else.
"""

from app.security.principal import Principal

TOP = ("admin", "super_admin")

# key -> name, blurb, staff roles that work in it
SECTIONS: dict[str, dict] = {
    "exams": {"name": "Examination", "blurb": "Backs, rechecks, hall tickets, results", "icon": "file",
              "staff": ("exam_cell", "hod", "principal", "vice_principal", *TOP)},
    "accounts": {"name": "Accounts", "blurb": "Every payment, receipt and refund", "icon": "rupee",
                 "staff": ("accounts", "principal", *TOP)},
    "admin_office": {"name": "Admin Office", "blurb": "ID cards, scholarships, certificates", "icon": "file",
                     "staff": ("clerk", "principal", "vice_principal", *TOP)},
    "placement": {"name": "Placement", "blurb": "Drives, internships, queries", "icon": "users",
                  "staff": ("placement", "hod", "principal", "vice_principal", *TOP)},
    "admin_tech": {"name": "Admin-Tech", "blurb": "Accounts, access and the system itself", "icon": "wrench",
                   "staff": ("tech_admin", "super_admin", "admin")},
    "academics": {"name": "Academics", "blurb": "Classes, attendance, marks, leave", "icon": "list",
                  "staff": ("faculty", "hod", "proctor", "principal", "vice_principal", *TOP)},
    "hostel": {"name": "Hostel", "blurb": "Rooms, night-outs, vacation stay", "icon": "home",
               "staff": ("warden", *TOP)},
    "mess": {"name": "Mess", "blurb": "Menu, feedback, rebate", "icon": "list",
             "staff": ("mess_manager", *TOP)},
    "library": {"name": "Library", "blurb": "Books, fines, suggestions", "icon": "file",
                "staff": ("librarian", *TOP)},
    "transport": {"name": "Transport", "blurb": "Routes, bus pass, parking", "icon": "bus",
                  "staff": ("estates", *TOP)},
    "student_affairs": {"name": "Student Affairs", "blurb": "Clubs, sports, NSS and NCC", "icon": "users",
                        "staff": ("activities", "principal", *TOP)},
    "health": {"name": "Health Centre", "blurb": "Appointments and medical help", "icon": "user",
               "staff": ("health", *TOP)},
    "security": {"name": "Security and Gate", "blurb": "Gate pass, visitors, SOS", "icon": "shield",
                 "staff": ("guard", "warden", *TOP)},
    "estates": {"name": "Maintenance and Estates", "blurb": "Repairs, room and hall booking", "icon": "wrench",
                "staff": ("estates", "technician", "warden", *TOP)},
    "stores": {"name": "Stores and Purchase", "blurb": "Requisitions, stock, vendors", "icon": "list",
               "staff": ("stores", *TOP)},
    "hr": {"name": "HR and Payroll", "blurb": "Staff leave, service book, payroll", "icon": "users",
           "staff": ("hr_officer", *TOP)},
    "welfare": {"name": "Grievance and Welfare", "blurb": "Grievances, counselling, accessibility", "icon": "user",
                "staff": ("grievance", "principal", *TOP)},
    "research": {"name": "Research", "blurb": "Projects, publications, grants", "icon": "file",
                 "staff": ("research", "hod", *TOP)},
    "alumni": {"name": "Alumni and Convocation", "blurb": "Alumni, degrees, convocation", "icon": "users",
               "staff": ("alumni", "principal", *TOP)},
    "quality": {"name": "Accreditation and Quality", "blurb": "NAAC, NBA, feedback reports", "icon": "list",
                "staff": ("principal", "vice_principal", *TOP)},
    "principal": {"name": "Principal's Office", "blurb": "Signing and approvals", "icon": "file",
                  "staff": ("principal", "vice_principal", "super_admin")},
}

# Pages each section owns: (title, sub, student route or None, staff route or None, staff roles or None = any in the section)
FEATURES: dict[str, list[tuple]] = {
    "exams": [
        ("Exams and hall tickets", "Register, get the ticket", "/exams", None, None),
        ("Results", "Grades and SGPA", "/results", None, None),
        ("Back papers", "Register for backs by subject", "/exams/backs", "/staff/exam-cell", None),
        ("Rechecks", "Recheck, with or without a photocopy", "/exams/recheck", "/staff/exam-cell/rechecks", None),
        ("Exam schedules", "Schedules, papers, door check", None, "/staff/exams", ("hod", "exam_cell", *TOP)),
        ("Seating and duties", "Seat plans and invigilators", None, "/staff/seating", ("exam_cell", *TOP)),
        ("My invigilation duties", "Rooms and times", None, "/staff/duties", ("faculty", "hod", "exam_cell", *TOP)),
    ],
    "accounts": [
        ("Fees and receipts", "Dues, pay, receipts", "/fees", "/staff/counter", None),
        ("Things to pay", "Charges raised by other sections", "/accounts/charges", None, None),
        ("Money requests", "Refunds, concessions, disputes", "/finance", "/staff/finance", None),
        ("Charges and rates", "Edit what each section charges", None, "/staff/rates", ("accounts", "principal", *TOP)),
    ],
    "admin_office": [
        ("Certificates", "Bonafide, TC, letters", "/certificates", "/staff/queue", None),
        ("Public enquiries", "Admissions and visitor questions", None, "/staff/enquiries", ("clerk", "principal", "vice_principal", *TOP)),
        ("Admissions pipeline", "Applications from first look to joining", None, "/staff/admissions", ("clerk", "principal", "vice_principal", *TOP)),
    ],
    "placement": [
        ("Drives and internships", "Apply and track", "/placements", "/staff/placements", None),
        ("My placement profile", "Skills, links and a short summary for recruiters", "/placement-profile", None, None),
        ("Offers and statistics", "My offers; placed, highest, average, median", "/offers", "/staff/offers", ("placement", "principal", "vice_principal", *TOP)),
    ],
    "admin_tech": [
        ("Roles and access", "Who can do what", None, "/staff/roles", None),
        ("Data and privacy", "Imports, access log, retention", None, "/staff/data", None),
        ("System", "Health, rates, audit chain", None, "/staff/system", None),
        ("Duplicate students", "Same person twice, or a shared mobile", None, "/staff/duplicates", None),
        ("Colleges", "Students and open requests per college", None, "/staff/colleges", ("super_admin",)),
    ],
    "academics": [
        ("My day", "Classes, deadlines and what needs you", "/my-day", None, None),
        ("Attendance", "Subject-wise, with warnings", "/attendance", "/staff/teach", None),
        ("Marks", "Internal and semester", "/marks", "/staff/setup", None),
        ("Timetable", "Classes and teacher messages", "/timetable", None, None),
        ("Electives", "Choose, add or drop optional subjects", "/electives", "/staff/electives", ("hod", "principal", "vice_principal", "admin", "super_admin")),
        ("Project or thesis", "Propose, get approved, report and see marks", "/projects", "/staff/projects", ("faculty", "hod", "principal", "vice_principal", "admin", "super_admin")),
        ("Substitute teachers", "Cover classes of teachers on leave", None, "/staff/cover", ("hod", "principal", "vice_principal", "admin", "super_admin")),
        ("Lab slots", "Book a practical seat; teachers open and mark slots", "/labs", "/staff/labs", ("faculty", "hod", "principal", "vice_principal", "admin", "super_admin")),
        ("Assignments", "Submit and see marks", "/assignments", None, None),
        ("Leave", "Medical, personal, duty", "/leave", "/staff/leave", None),
        ("Calendar", "The next 30 days", "/calendar", None, None),
    ],
    "hostel": [
        ("My room", "Roommates, free beds, room change or swap", "/hostel", "/staff/hostel", None),
        ("Gate pass", "Go out, come back", "/gate", "/staff/queue", None),
    ],
    "mess": [("Mess", "Menu, feedback, rebate", "/mess", "/staff/mess", None)],
    "library": [("Library", "Search, renew, fines", "/library", "/staff/library", None)],
    "transport": [("Transport", "Routes and delays", "/transport", "/staff/transport", None)],
    "student_affairs": [
        ("Clubs", "Openings, auditions, events", "/clubs", "/staff/clubs", None),
        ("NSS, NCC and sports", "Enrol and track your hours", "/activities", "/staff/activities", None),
    ],
    "health": [
        ("Appointments", "Health centre and counselling", "/health", "/staff/health", None),
    ],
    "security": [
        ("Visitors", "Register a guest", "/visitors", "/staff/scan", None),
        ("Safety and help", "SOS, contacts", "/safety", "/staff/safety", None),
        ("Lost and found", "Post or claim", "/lost-found", None, None),
        ("Incident register", "Log and close security incidents", None, "/staff/incidents", ("guard", "warden", "principal", "vice_principal", *TOP)),
    ],
    "estates": [
        ("Book a hall or lab", "Check free times, request a slot", "/book", "/book", None),
        ("Venue desk", "Approve bookings, add venues", None, "/staff/venues", None),
        ("Complaints", "Report a problem", "/complaints", "/staff/queue", None),
        ("Upkeep schedule", "Recurring jobs and when they are due", None, "/staff/upkeep", ("estates", "technician", "warden", "principal", "vice_principal", *TOP)),
    ],
    "stores": [
        ("Stock and assets", "Items, issues, low stock, asset status", None, "/staff/stores", None),
        ("Vendors, tenders and budgets", "Quotes, awards and what each department has left", None, "/staff/procurement", ("stores", "accounts", "principal", "vice_principal", *TOP)),
    ],
    "hr": [
        ("My appraisal", "Yearly self-appraisal", None, "/staff/appraisal", ("faculty", "hod", "hr_officer", "clerk", "warden", "accounts", "librarian", "technician", "mess_manager", "guard", "exam_cell", "placement", "tech_admin", "health", "estates", "stores", "research", "alumni", "activities", "principal", "vice_principal", *TOP)),
        ("My service book", "Joining, promotions, postings, awards", None, "/staff/service-book", ("faculty", "hod", "hr_officer", "clerk", "warden", "accounts", "librarian", "technician", "mess_manager", "guard", "exam_cell", "placement", "tech_admin", "health", "estates", "stores", "research", "alumni", "activities", "principal", "vice_principal", *TOP)),
        ("My payslips", "Monthly pay record", None, "/staff/payslips", ("faculty", "hod", "hr_officer", "clerk", "warden", "accounts", "librarian", "technician", "mess_manager", "guard", "exam_cell", "placement", "tech_admin", "health", "estates", "stores", "research", "alumni", "activities", "principal", "vice_principal", *TOP)),
        ("Enter payslips", "Monthly pay for staff, with a CSV", None, "/staff/payslip-desk", ("hr_officer", "admin", "super_admin")),
        ("Staff service books", "Add and read anyone's record", None, "/staff/hr-book", ("hr_officer", "principal", "vice_principal", *TOP)),
        ("Staff leaving", "Hand over work and close the account", None, "/staff/offboard", ("hr_officer", "principal", "vice_principal", *TOP)),
        ("Leave balance", "Casual, medical, earned: what is left", None, "/staff/leave-balance", ("faculty", "hod", "hr_officer", "clerk", "warden", "accounts", "librarian", "technician", "mess_manager", "guard", "exam_cell", "placement", "tech_admin", "health", "estates", "stores", "research", "alumni", "activities", "principal", "vice_principal", *TOP)),
        ("Who is away", "Staff on leave today", None, "/staff/away", ("hr_officer", "principal", "vice_principal", *TOP)),
    ],
    "welfare": [
        ("Report privately", "Grievances and ragging", "/report", "/staff/grievances", None),
        ("Student forum", "Raise and vote on issues", "/forum", "/staff/forum", None),
        ("Support plan", "Scribe, extra time, ramps and rooms", "/support", None, None),
        ("Support plans", "Record and review who needs support", None, "/staff/support", ("grievance", "principal", "admin", "super_admin", "exam_cell", "warden")),
        ("Counselling follow-ups", "Private notes and who to see today", None, "/staff/counselling", ("grievance",)),
        ("Notices", "From the college", "/notices", "/staff/notices", None),
    ],
    "research": [
        ("Publications", "Record yours; the research cell verifies", None, "/staff/research", ("faculty", "hod", "research", "principal", "vice_principal", *TOP)),
    ],
    "alumni": [
        ("Mentors", "Graduates who offered to guide you", "/mentors", "/staff/alumni", None),
        ("Convocation", "Register for the degree ceremony", "/convocation", "/staff/convocation", ("alumni", "principal", "vice_principal", "admin", "super_admin")),
    ],
    "quality": [
        ("Course feedback", "Anonymous, once a term", "/feedback", "/staff/feedback", ("hod", "principal", "vice_principal", "admin", "super_admin", "faculty")),
    ],
    "principal": [
        ("Overview", "Everything waiting across the college", None, "/staff/overview", ("principal", "vice_principal", "admin", "super_admin")),
        ("Signing", "Certificates waiting for the principal", None, "/staff/signing", None),
    ],
}

F = lambda name, label, type="text", required=True, options=None: {  # noqa: E731
    "name": name, "label": label, "type": type, "required": required, "options": options or [],
}

# key -> section, label, blurb, fields, fee code (None = free), the page the student comes back to
CATALOG: dict[str, dict] = {
    "id_card_new": {"section": "admin_office", "label": "New ID card", "blurb": "First card, or after a change of branch or photo", "fee": "id_card_new",
                    "fields": [F("reason", "Why do you need it?", "choice", options=["First card", "Photo changed", "Name correction", "Other"]), F("photo_note", "Anything the office should know", "longtext", False)]},
    "id_card_lost": {"section": "admin_office", "label": "Lost or damaged ID card", "blurb": "A replacement, after a small fee", "fee": "id_card_lost",
                     "fields": [F("what", "What happened?", "choice", options=["Lost", "Damaged", "Stolen"]), F("when", "When?", "date")]},
    "scholarship_apply": {"section": "admin_office", "label": "Scholarship application", "blurb": "State, central or institute schemes", "fee": None,
                          "fields": [F("scheme", "Scheme", "choice", options=["Post-matric (SC/ST/OBC)", "Merit", "Minority", "Odisha state scheme", "Institute fee waiver", "Other"]), F("family_income", "Family income per year (Rs)", "number"), F("category", "Category", "choice", options=["General", "SC", "ST", "OBC", "EWS", "Minority"]), F("details", "Anything else", "longtext", False)]},
    "fee_waiver": {"section": "admin_office", "label": "Fee waiver", "blurb": "Ask for a waiver with a reason", "fee": None,
                   "fields": [F("amount", "Amount you ask to be waived (Rs)", "number"), F("reason", "Reason", "longtext")]},
    "migration_cert": {"section": "admin_office", "label": "Migration certificate", "blurb": "For moving to another university", "fee": "migration_cert",
                       "fields": [F("university", "Moving to which university?"), F("reason", "Reason", "longtext", False)]},
    "character_cert": {"section": "admin_office", "label": "Character certificate", "blurb": "Issued by the office after a conduct check", "fee": "character_cert",
                       "fields": [F("purpose", "What is it for?")]},
    "name_correction": {"section": "admin_office", "label": "Correct my record", "blurb": "Name, date of birth, contact details", "fee": None,
                        "fields": [F("field", "What is wrong?", "choice", options=["Name", "Date of birth", "Mobile", "Address", "Photo", "Other"]), F("correct", "What it should be"), F("proof", "Document you will show")]},
    "duplicate_marksheet": {"section": "exams", "label": "Duplicate marksheet", "blurb": "A copy of a semester marksheet", "fee": "duplicate_marksheet",
                            "fields": [F("semester", "Semester", "number"), F("why", "Why", "choice", options=["Lost", "Damaged", "Extra copy"])]},
    "provisional_degree": {"section": "exams", "label": "Provisional certificate", "blurb": "After the last semester", "fee": None,
                           "fields": [F("graduation_year", "Year of passing", "number"), F("purpose", "What is it for?", "text", False)]},
    "exam_query": {"section": "exams", "label": "Ask the Examination section", "blurb": "Marks, schedule or any exam question", "fee": None,
                   "fields": [F("question", "Your question", "longtext")]},
    "placement_query": {"section": "placement", "label": "Ask Placement", "blurb": "Eligibility, drives, documents", "fee": None,
                        "fields": [F("question", "Your question", "longtext")]},
    "internship_noc": {"section": "placement", "label": "Internship NOC or letter", "blurb": "For an internship you found yourself", "fee": None,
                       "fields": [F("company", "Company"), F("role", "Role"), F("from", "From", "date"), F("to", "To", "date"), F("letter_to", "Address the letter to", "text", False)]},
    "tech_help": {"section": "admin_tech", "label": "Login or app problem", "blurb": "Cannot sign in, wrong details, app errors", "fee": None,
                  "fields": [F("problem", "What is going wrong?", "longtext"), F("where", "Which page?", "text", False)]},
    "vacation_stay": {"section": "hostel", "label": "Vacation stay", "blurb": "Stay in the hostel during a break", "fee": None,
                      "fields": [F("from", "From", "date"), F("to", "To", "date"), F("reason", "Reason", "longtext")]},
    "income_caste_verification": {"section": "admin_office", "label": "Caste, income or domicile verification", "blurb": "Office checks your documents for a scholarship or fee concession", "fee": None,
                                  "fields": [F("kind", "Which certificate", "choice", options=["Caste", "Income", "Domicile"]), F("certificate_no", "Certificate number"), F("issued_by", "Issued by (office and district)"), F("valid_till", "Valid till", "date", False)]},
    "readmission": {"section": "admin_office", "label": "Readmission, detention appeal or transfer", "blurb": "Come back after a break, appeal a detention, or ask for a transfer", "fee": None,
                    "fields": [F("what", "What", "choice", options=["Readmission after a break", "Appeal against detention", "Transfer to another college", "Withdraw from the course"]), F("semester", "Semester", "number"), F("reason", "Why", "longtext")]},
    "address_guardian_update": {"section": "admin_office", "label": "Local guardian and address", "blurb": "Who the college calls in an emergency", "fee": None,
                                "fields": [F("guardian_name", "Local guardian's name"), F("guardian_phone", "Guardian's phone"), F("relation", "Relation"), F("address", "Address in town", "longtext")]},
    "club_budget": {"section": "student_affairs", "label": "Club budget or election request", "blurb": "Funds for a club event, or hold a club election", "fee": None,
                    "fields": [F("club", "Club"), F("what", "What", "choice", options=["Event budget", "Equipment", "Club election"]), F("amount", "Amount (Rs, if money)", "number", False), F("details", "Plan", "longtext")]},
    "guest_lecture": {"section": "academics", "label": "Guest lecture or workshop", "blurb": "Approval, with the speaker's honorarium", "fee": None,
                      "fields": [F("speaker", "Speaker and organisation"), F("topic", "Topic"), F("date", "Date", "date"), F("honorarium", "Honorarium (Rs)", "number", False), F("audience", "Who attends")]},
    "contractor_pass": {"section": "security", "label": "Contractor or vendor pass", "blurb": "Workers who need to enter the campus", "fee": None,
                        "fields": [F("company", "Company"), F("people", "How many people", "number"), F("work", "Work to be done"), F("from", "From", "date"), F("to", "To", "date")]},
    "discipline_appeal": {"section": "welfare", "label": "Appeal a disciplinary action or fine", "blurb": "Private; read only by the grievance cell", "fee": None,
                          "fields": [F("action", "What was imposed"), F("why", "Why it should be reconsidered", "longtext")]},
    "bus_pass": {"section": "transport", "label": "Bus pass", "blurb": "New or renewal", "fee": "bus_pass",
                 "fields": [F("route", "Route"), F("stop", "Stop")]},
    "parking_permit": {"section": "transport", "label": "Parking permit", "blurb": "Two or four wheeler", "fee": "parking_permit",
                       "fields": [F("vehicle", "Vehicle number"), F("type", "Type", "choice", options=["Two wheeler", "Four wheeler"])]},
    "book_suggestion": {"section": "library", "label": "Suggest a book", "blurb": "Ask the library to buy one", "fee": None,
                        "fields": [F("title", "Title"), F("author", "Author"), F("why", "Why", "longtext", False)]},
    "inter_library": {"section": "library", "label": "Inter-library loan", "blurb": "From another library", "fee": None,
                      "fields": [F("title", "Title"), F("library", "From which library", "text", False)]},
    "sports_booking": {"section": "student_affairs", "label": "Sports ground or equipment", "blurb": "Book a slot", "fee": None,
                       "fields": [F("what", "What", "choice", options=["Cricket ground", "Football ground", "Basketball court", "Badminton court", "Gym", "Equipment"]), F("date", "Date", "date"), F("slot", "Slot", "choice", options=["Morning", "Afternoon", "Evening"])]},
    "volunteer_hours": {"section": "student_affairs", "label": "NSS or NCC hours certificate", "blurb": "Certificate of volunteer hours", "fee": None,
                        "fields": [F("unit", "NSS or NCC", "choice", options=["NSS", "NCC"]), F("hours", "Hours", "number"), F("activity", "Activity")]},
    "counselling": {"section": "welfare", "label": "Counselling appointment", "blurb": "Private, with a counsellor", "fee": None,
                    "fields": [F("preferred", "Preferred days", "text", False), F("note", "Anything you want to share (optional)", "longtext", False)]},
    "accessibility": {"section": "welfare", "label": "Accessibility support", "blurb": "Scribe, seating, aids, ramps", "fee": None,
                      "fields": [F("need", "What do you need?", "longtext"), F("for", "For", "choice", options=["Exams", "Classes", "Hostel", "Everything"])]},
    "alumni_register": {"section": "alumni", "label": "Alumni registration", "blurb": "For students who have passed out", "fee": None,
                        "fields": [F("passing_year", "Year of passing", "number"), F("employer", "Where do you work?", "text", False), F("city", "City", "text", False)]},
    "convocation": {"section": "alumni", "label": "Convocation registration", "blurb": "Register for your degree ceremony", "fee": None,
                    "fields": [F("graduation_year", "Year of passing", "number"), F("guests", "Guests coming", "number", False), F("attire", "Gown size", "choice", False, ["S", "M", "L", "XL"])]},
}

CATALOG["grace_marks"] = {"section": "exams", "label": "Grace marks or moderation", "blurb": "If you missed a pass by a few marks", "fee": None,
    "fields": [F("code", "Subject code"), F("marks_short", "Marks short of passing", "number"), F("reason", "Anything the exam cell should know", "longtext", False)]}
CATALOG["fee_extension"] = {"section": "accounts", "label": "More time to pay a fee", "blurb": "Ask for up to 30 days more on one due, once", "fee": None,
    "fields": [F("head", "Which fee (as it shows on your dues)"), F("days", "Days you need (1 to 30)", "number"), F("reason", "Why you need more time", "longtext")]}
CATALOG["project_proposal"] = {"section": "academics", "label": "Project or thesis proposal", "blurb": "Topic, guide and a short abstract", "fee": None,
    "fields": [F("title", "Title"), F("guide", "Preferred guide (staff name)", "text", False), F("abstract", "Abstract", "longtext")]}
CATALOG["thesis_submission"] = {"section": "academics", "label": "Submit project report", "blurb": "Link to your report for the guide and the department", "fee": None,
    "fields": [F("title", "Title"), F("link", "Link to the report"), F("note", "Note", "longtext", False)]}
CATALOG["mentor_request"] = {"section": "alumni", "label": "Ask for a mentor", "blurb": "The alumni cell will introduce you to a graduate", "fee": None,
    "fields": [F("topic", "What do you want guidance on?"), F("details", "A little about you", "longtext", False)]}
CATALOG["counselling_follow"] = {"section": "health", "label": "Ask the health centre something", "blurb": "Certificates, records, a question", "fee": None,
    "fields": [F("details", "What do you need?", "longtext")]}

# ---- requests staff make to a section ("for": "staff"), and some both may make ("for": "both")
CATALOG.update({
    "staff_leave": {"section": "hr", "for": "staff", "label": "Apply for leave", "blurb": "Casual, medical, earned, duty", "fee": None,
                    "fields": [F("type", "Type of leave", "choice", options=["Casual", "Medical", "Earned", "Duty", "Maternity or paternity", "Other"]), F("from", "From", "date"), F("to", "To", "date"), F("reason", "Reason", "longtext"), F("substitute", "Who will cover your classes or duties?", "text", False)]},
    "payslip_query": {"section": "hr", "for": "staff", "label": "Payslip or salary query", "blurb": "Wrong amount, missing month, deductions", "fee": None,
                      "fields": [F("month", "Which month?"), F("query", "What is wrong?", "longtext")]},
    "service_certificate": {"section": "hr", "for": "staff", "label": "Experience or service certificate", "blurb": "For loans, visas or other jobs", "fee": None,
                            "fields": [F("purpose", "What is it for?")]},
    "requisition": {"section": "stores", "for": "staff", "label": "Purchase requisition", "blurb": "Ask stores to buy or issue items", "fee": None,
                    "fields": [F("item", "Item"), F("quantity", "Quantity", "number"), F("estimate", "Estimated cost (Rs)", "number", False), F("justification", "Why is it needed?", "longtext")]},
    "stock_issue": {"section": "stores", "for": "staff", "label": "Issue from stock", "blurb": "Stationery, lab consumables, spares", "fee": None,
                    "fields": [F("item", "Item"), F("quantity", "Quantity", "number"), F("for_what", "For what?", "text", False)]},
    "repair_request": {"section": "estates", "for": "staff", "label": "Repair or maintenance", "blurb": "Classroom, lab, office or quarters", "fee": None,
                       "fields": [F("location", "Where?"), F("problem", "What is wrong?", "longtext")]},
    "vehicle_request": {"section": "estates", "for": "staff", "label": "Vehicle request", "blurb": "College vehicle for official travel", "fee": None,
                        "fields": [F("date", "Date", "date"), F("from", "From"), F("to", "To"), F("people", "People travelling", "number"), F("purpose", "Purpose")]},
    "staff_tech_help": {"section": "admin_tech", "for": "staff", "label": "Login, role or system help", "blurb": "Cannot sign in, need a role, something is broken", "fee": None,
                        "fields": [F("problem", "What do you need?", "longtext")]},
    "grant_claim": {"section": "research", "for": "staff", "label": "Grant or project claim", "blurb": "Spend or reimbursement against a project", "fee": None,
                    "fields": [F("project", "Project or grant"), F("amount", "Amount (Rs)", "number"), F("details", "Details", "longtext")]},
    "conference_travel": {"section": "research", "for": "staff", "label": "Conference or training approval", "blurb": "With travel and registration claim", "fee": None,
                          "fields": [F("event", "Event"), F("where", "Where"), F("from", "From", "date"), F("to", "To", "date"), F("amount", "Amount you will claim (Rs)", "number", False)]},
    "faculty_workload": {"section": "quality", "for": "staff", "label": "Submit course file or workload sheet", "blurb": "For accreditation records", "fee": None,
                         "fields": [F("term", "Term"), F("details", "Summary", "longtext")]},
})


def section_staff(key: str) -> tuple[str, ...]:
    return SECTIONS[key]["staff"]


def works_in(who: Principal, key: str) -> bool:
    return who.kind == "staff" and who.has_role(*SECTIONS[key]["staff"])


def view_for(who: Principal) -> list[dict]:
    """The sections this person sees, with the pages and request types that apply to them."""
    out = []
    for key, sec in SECTIONS.items():
        staff_here = works_in(who, key)
        feats = []
        for title, sub, s_route, st_route, st_roles in FEATURES.get(key, []):
            if who.kind == "student" and s_route:
                feats.append({"title": title, "sub": sub, "to": s_route})
            elif who.kind == "staff" and st_route and (
                (st_roles and who.has_role(*st_roles)) or (st_roles is None and staff_here)
            ):
                feats.append({"title": title, "sub": sub, "to": st_route})
        kind = "staff" if who.kind == "staff" else "student"
        types = [
            {"key": k, "label": c["label"], "blurb": c["blurb"], "fee": c["fee"]}
            for k, c in CATALOG.items()
            if c["section"] == key and c.get("for", "student") in (kind, "both")
        ]
        if who.kind == "student" and (feats or types):
            out.append({"key": key, "name": sec["name"], "blurb": sec["blurb"], "icon": sec["icon"],
                        "features": feats, "types": types})
        elif who.kind == "staff" and (staff_here or feats or types):
            out.append({"key": key, "name": sec["name"], "blurb": sec["blurb"], "icon": sec["icon"],
                        "features": feats, "types": types, "works_here": staff_here})
    return out
