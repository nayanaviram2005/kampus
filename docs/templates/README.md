# CSV import templates

`students.csv` is the file a college prepares from its admission records.

| Column | Required | Notes |
|---|---|---|
| registration_no | yes | 10 digits, checked against the BPUT format (year, programme, college, serial) |
| full_name | yes | as on the admission record |
| date_of_birth | yes | `2005-03-14` or `14/03/2005` |
| gender | yes | M, F or O |
| mobile | yes | 10-digit Indian mobile; this is the number SMS commands are recognised by |
| college_email | yes | unique |
| branch_code | yes | one of the codes loaded in the system (CSE, IT, ECE, EE, ME, CE, MCA, MBA, MTCSE) |
| residence_type | yes | `hosteller` or `day_scholar` |
| permanent_address | yes | |
| personal_email, preferred_language (en/or/hi), permanent_district, permanent_pin | no | |

Check a file without writing anything, then load it:

```powershell
cd backend
.\.venv\Scripts\python -m app.importer students ..\docs\templates\students.csv
.\.venv\Scripts\python -m app.importer students ..\docs\templates\students.csv --commit
```

Bad rows are listed with the line number and the reason and are skipped; good rows still load.
Existing students are never overwritten. Loaded rows are tagged `import_source = csv-import`.
Hostel bed allotment, guardians and fee dues are loaded separately by the registrar's office
(see docs/MIGRATION.md).
