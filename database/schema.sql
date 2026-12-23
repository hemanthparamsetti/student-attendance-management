-- Student Attendance Management System - SQLite Schema
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    roll_no TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL,
    department TEXT NOT NULL DEFAULT 'General',
    year INTEGER NOT NULL DEFAULT 1 CHECK (year BETWEEN 1 AND 6),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS attendance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    attendance_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('Present', 'Absent')),
    marked_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (student_id, attendance_date),
    FOREIGN KEY (student_id) REFERENCES students (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_attendance_date
    ON attendance (attendance_date);

CREATE INDEX IF NOT EXISTS idx_attendance_student
    ON attendance (student_id);
