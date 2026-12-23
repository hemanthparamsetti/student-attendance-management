# Student Attendance Management System

A simple, zero-dependency **Python + SQLite** web application built to replace manual paper attendance registers in colleges. Faculty can manage students and mark daily attendance quickly, while students can look up their attendance percentage and daily history.

## Features
- **Student Management (CRUD)**: Add, edit, search, filter (by department/year), and delete students with duplicate roll number protection.
- **Daily Attendance Marking**: Pick any date, toggle Present/Absent per student (or use *All Present* / *All Absent*), and save cleanly without duplicates. Re-saving updates that day's record.
- **Automatic Percentage Calculation**: Live attendance percentages and present/absent counts computed automatically from SQLite.
- **Below 75% Shortage Report**: Dedicated view listing all students below 75% attendance (with adjustable threshold), exact **classes needed to reach 75%**, and one-click CSV export.
- **Student Portal**: Students enter their Roll Number to see their current percentage, shortage warning (or safe absences count), and full date-by-date attendance log.
- **No external packages required**: Uses only Python's standard library (`sqlite3`, `http.server`, `csv`, `json`).

## Database
This repository includes both the ready-to-use SQLite database and readable SQL scripts:
- `attendance.db` — pre-populated SQLite database with sample students and 12 weekdays of attendance.
- `database/schema.sql` — table definitions (`students`, `attendance`), constraints, and indexes.
- `database/seed.sql` — sample `INSERT` statements exported from `attendance.db`.

You can recreate a fresh database from the SQL scripts at any time:
```powershell
python3.15 -c "import sqlite3, pathlib; c=sqlite3.connect('new_attendance.db'); c.executescript(pathlib.Path('database/schema.sql').read_text()); c.executescript(pathlib.Path('database/seed.sql').read_text()); c.close()"
```

> **Privacy note:** `attendance.db` and `database/seed.sql` contain fictional sample data only. If you use this project with real student records in a public GitHub repo, remove/ignore `attendance.db` in `.gitignore`.

## How to Run

1. Open a terminal in this folder:
   ```powershell
   cd C:\Users\heman\.gemini\antigravity\scratch\student-attendance-management
   ```
2. Start the server (using your installed Python executable):
   ```powershell
   python3.15 app.py
   ```
   *(If `python` is in your PATH, `python app.py` works too.)*
3. Open **http://127.0.0.1:8000** in your browser.

Pass `--no-seed` if you want to start with an empty database:
```powershell
python3.15 app.py --no-seed
```

## Run Tests
```powershell
python3.15 -m unittest discover -s tests -v
```

## Upload to GitHub
```powershell
cd C:\Users\heman\.gemini\antigravity\scratch\student-attendance-management
git init -b main
git add .
git commit -m "Initial commit: Student Attendance Management System with SQLite DB"
git remote add origin https://github.com/<your-username>/<your-repo-name>.git
git push -u origin main
```

## Project Structure
```text
student-attendance-management/
├── app.py              # Zero-dependency HTTP server & REST API
├── db.py               # SQLite schema, CRUD, attendance & % logic
├── attendance.db       # SQLite database (sample data)
├── database/
│   ├── schema.sql      # Readable SQLite schema
│   └── seed.sql        # Sample seed INSERT statements
├── static/
│   ├── index.html      # Single-page UI layout
│   ├── styles.css      # Clean responsive styling
│   └── app.js          # Frontend state, API calls & interactions
├── tests/
│   └── test_app.py     # Unit & live API tests
├── .gitignore
└── README.md
```
