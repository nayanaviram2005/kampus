# ID formats and their limits

Code: `backend/app/ids/` (parsers), `backend/app/reference/tables.py` (lookup data).

## Student registration number: `YY PP CCC SSS`
`2301289262` = admitted 2023, programme `01` (B.Tech, regular), college `289`, serial `262`.

Derived, never stored: admission year, programme, entry type, college, batch label, expected
graduation year, current year and semester (from today's date and the academic calendar).
Lateral entry joins year 2, so it graduates a year earlier than a regular student.

## Teacher ID: `T` + 9 digits
- Standard: `T YY DD CCC SS` (year, discipline code, college, serial).
- 2017 variant: `T 17 S CCC SSS`. The parser tries both readings and picks the one whose
  college is known. If both or neither fit, it returns `needs_confirmation` with both
  candidates instead of guessing.
- The year is when BPUT generated the ID, not the joining date. Joining date is a stored field.
- The discipline code is a registration label, not the teacher's current department.

## Known limits
- **All code tables are unverified.** They come from a pasted summary, not an official BPUT key.
  Check them against real registration numbers before relying on them. Every row has
  `verified=False`.
- Unknown codes produce warnings, never errors, so a new code cannot break an import.
- Student and teacher code tables are separate on purpose: `09` means M.Arch for a student and
  Mathematics for a teacher.
- Registration numbers and teacher IDs are identifiers, not secrets. Never use them as a
  credential.
- Block 2 moves these tables into the database so an administrator can edit them.
