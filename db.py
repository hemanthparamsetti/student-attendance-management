"""SQLite database layer for the Student Attendance Management System."""

from __future__ import annotations

import math
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterator

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "attendance.db"
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VALID_STATUSES = {"Present", "Absent"}


def validate_date(value: str) -> str:
    """Validate and return an ISO date string (YYYY-MM-DD)."""
    if not isinstance(value, str) or not DATE_PATTERN.match(value.strip()):
        raise ValueError("Date must be in YYYY-MM-DD format.")
    cleaned = value.strip()
    date.fromisoformat(cleaned)  # Raises ValueError for invalid calendar dates
    return cleaned


def validate_status(value: str) -> str:
    """Validate and normalize an attendance status."""
    if not isinstance(value, str):
        raise ValueError("Status must be 'Present' or 'Absent'.")
    normalized = value.strip().capitalize()
    if normalized not in VALID_STATUSES:
        raise ValueError("Status must be 'Present' or 'Absent'.")
    return normalized


def classes_needed_for_75(present: int, total: int) -> int:
    """Return minimum consecutive Present classes needed to reach >= 75%."""
    if total == 0:
        return 0
    if (present / total) * 100 >= 75.0:
        return 0
    # (present + x) / (total + x) >= 3/4  =>  x >= 3*total - 4*present
    return max(0, math.ceil(3 * total - 4 * present))


def safe_absences_for_75(present: int, total: int) -> int:
    """Return how many upcoming classes a student can miss while staying >= 75%."""
    if total == 0 or (present / total) * 100 < 75.0:
        return 0
    # present / (total + y) >= 3/4  =>  y <= (4*present - 3*total) / 3
    return max(0, (4 * present - 3 * total) // 3)


def compute_stats(present: int, total: int) -> dict[str, Any]:
    """Compute attendance percentage and helper metrics."""
    if total == 0:
        return {
            "total_classes": 0,
            "present_count": 0,
            "absent_count": 0,
            "percentage": None,
            "is_below_75": False,
            "classes_needed": 0,
            "safe_absences": 0,
        }
    percentage = round((present / total) * 100, 2)
    return {
        "total_classes": total,
        "present_count": present,
        "absent_count": total - present,
        "percentage": percentage,
        "is_below_75": percentage < 75.0,
        "classes_needed": classes_needed_for_75(present, total),
        "safe_absences": safe_absences_for_75(present, total),
    }


class AttendanceDB:
    """Encapsulates all SQLite queries and business logic."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        """Create required tables and indexes if they do not exist."""
        with self._connect() as conn:
            conn.executescript(
                """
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
                """
            )

    def seed_if_empty(self) -> bool:
        """Insert sample students and attendance records if the DB has no students."""
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
            if count > 0:
                return False

            sample_students = [
                ("22CSE001", "Ananya Reddy", "CSE", 2),
                ("22CSE002", "Karthik Nair", "CSE", 2),
                ("22CSE003", "Priya Sharma", "CSE", 2),
                ("22CSE004", "Rahul Verma", "CSE", 2),
                ("22ECE001", "Sneha Rao", "ECE", 2),
                ("22ECE002", "Sai Krishna", "ECE", 2),
                ("22ECE003", "Divya Menon", "ECE", 2),
                ("22MEC001", "Arjun Patel", "MECH", 3),
                ("22MEC002", "Lakshmi Devi", "MECH", 3),
                ("22CIV001", "Vikram Joshi", "CIVIL", 1),
            ]
            conn.executemany(
                "INSERT INTO students (roll_no, name, department, year) VALUES (?, ?, ?, ?)",
                sample_students,
            )

            rows = conn.execute("SELECT id, roll_no FROM students ORDER BY id").fetchall()
            # Generate 12 recent weekday dates (oldest -> newest, ending yesterday/today)
            dates: list[str] = []
            cursor = date.today()
            while len(dates) < 12:
                if cursor.weekday() < 5:  # Mon-Fri
                    dates.append(cursor.isoformat())
                cursor -= timedelta(days=1)
            dates.reverse()

            # Pattern of present counts over 12 days so there is a realistic mix >=75% and <75%
            # 12/12=100%, 11/12=91.7%, 10/12=83.3%, 9/12=75%, 8/12=66.7%, 7/12=58.3%, 6/12=50%
            attendance_patterns = {
                "22CSE001": [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1],  # 100.0%
                "22CSE002": [1, 1, 0, 1, 0, 1, 0, 1, 1, 0, 1, 1],  # 66.7% (below 75)
                "22CSE003": [1, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1, 1],  # 91.7%
                "22CSE004": [0, 1, 0, 1, 1, 0, 1, 0, 1, 0, 1, 1],  # 58.3% (below 75)
                "22ECE001": [1, 1, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1],  # 83.3%
                "22ECE002": [1, 0, 1, 1, 1, 0, 1, 1, 1, 0, 1, 1],  # 75.0% (borderline safe)
                "22ECE003": [1, 0, 0, 1, 0, 1, 0, 1, 0, 1, 1, 0],  # 50.0% (below 75)
                "22MEC001": [1, 1, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1],  # 91.7%
                "22MEC002": [1, 1, 0, 1, 1, 1, 1, 0, 1, 1, 1, 1],  # 83.3%
                "22CIV001": [1, 0, 1, 0, 1, 1, 1, 0, 1, 1, 0, 1],  # 66.7% (below 75)
            }

            records: list[tuple[int, str, str]] = []
            for row in rows:
                pattern = attendance_patterns.get(row["roll_no"], [1] * len(dates))
                for d_str, is_present in zip(dates, pattern):
                    status = "Present" if is_present else "Absent"
                    records.append((row["id"], d_str, status))

            conn.executemany(
                """
                INSERT INTO attendance (student_id, attendance_date, status)
                VALUES (?, ?, ?)
                """,
                records,
            )
            return True

    # ---- Student CRUD ----

    @staticmethod
    def _clean_student_fields(data: dict[str, Any]) -> tuple[str, str, str, int]:
        roll_no = str(data.get("roll_no", "")).strip().upper()
        name = str(data.get("name", "")).strip()
        department = str(data.get("department", "General")).strip() or "General"
        raw_year = data.get("year", 1)

        if not roll_no:
            raise ValueError("Roll number is required.")
        if len(roll_no) > 30:
            raise ValueError("Roll number must be 30 characters or fewer.")
        if not name:
            raise ValueError("Student name is required.")
        if len(name) > 100:
            raise ValueError("Student name must be 100 characters or fewer.")
        try:
            year = int(raw_year)
        except (TypeError, ValueError) as exc:
            raise ValueError("Year must be a number between 1 and 6.") from exc
        if not (1 <= year <= 6):
            raise ValueError("Year must be between 1 and 6.")

        return roll_no, name, department, year

    def add_student(self, data: dict[str, Any]) -> dict[str, Any]:
        roll_no, name, department, year = self._clean_student_fields(data)
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO students (roll_no, name, department, year)
                    VALUES (?, ?, ?, ?)
                    """,
                    (roll_no, name, department, year),
                )
                student_id = cursor.lastrowid
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Roll number '{roll_no}' already exists.") from exc
        return self.get_student(student_id)

    def update_student(self, student_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        roll_no, name, department, year = self._clean_student_fields(data)
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    """
                    UPDATE students
                    SET roll_no = ?, name = ?, department = ?, year = ?
                    WHERE id = ?
                    """,
                    (roll_no, name, department, year, student_id),
                )
                if cursor.rowcount == 0:
                    return None
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Roll number '{roll_no}' already exists.") from exc
        return self.get_student(student_id)

    def delete_student(self, student_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
            return cursor.rowcount > 0

    def get_student(self, student_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    s.id,
                    s.roll_no,
                    s.name,
                    s.department,
                    s.year,
                    s.created_at,
                    COUNT(a.id) AS total_classes,
                    COALESCE(SUM(CASE WHEN a.status = 'Present' THEN 1 ELSE 0 END), 0) AS present_count
                FROM students s
                LEFT JOIN attendance a ON a.student_id = s.id
                WHERE s.id = ?
                GROUP BY s.id
                """,
                (student_id,),
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            item.update(compute_stats(item["present_count"], item["total_classes"]))
            return item

    def list_students(
        self,
        search: str = "",
        department: str = "",
        year: int | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        if search.strip():
            like = f"%{search.strip()}%"
            clauses.append("(s.roll_no LIKE ? OR s.name LIKE ?)")
            params.extend([like, like])
        if department.strip():
            clauses.append("UPPER(s.department) = UPPER(?)")
            params.append(department.strip())
        if year is not None:
            clauses.append("s.year = ?")
            params.append(year)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    s.id,
                    s.roll_no,
                    s.name,
                    s.department,
                    s.year,
                    s.created_at,
                    COUNT(a.id) AS total_classes,
                    COALESCE(SUM(CASE WHEN a.status = 'Present' THEN 1 ELSE 0 END), 0) AS present_count
                FROM students s
                LEFT JOIN attendance a ON a.student_id = s.id
                {where_sql}
                GROUP BY s.id
                ORDER BY s.roll_no ASC
                """,
                params,
            ).fetchall()

        students: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item.update(compute_stats(item["present_count"], item["total_classes"]))
            students.append(item)
        return students

    def list_departments(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT department FROM students ORDER BY department ASC"
            ).fetchall()
        return [row["department"] for row in rows]

    # ---- Attendance Operations ----

    def get_attendance_for_date(self, attendance_date: str) -> list[dict[str, Any]]:
        clean_date = validate_date(attendance_date)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    s.id AS student_id,
                    s.roll_no,
                    s.name,
                    s.department,
                    s.year,
                    a.status
                FROM students s
                LEFT JOIN attendance a
                    ON a.student_id = s.id AND a.attendance_date = ?
                ORDER BY s.roll_no ASC
                """,
                (clean_date,),
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_attendance(
        self, attendance_date: str, records: list[dict[str, Any]]
    ) -> dict[str, Any]:
        clean_date = validate_date(attendance_date)
        if not isinstance(records, list) or not records:
            raise ValueError("Attendance records list cannot be empty.")

        normalized_rows: list[tuple[int, str, str]] = []
        for entry in records:
            if not isinstance(entry, dict):
                raise ValueError("Each attendance entry must be an object.")
            try:
                student_id = int(entry.get("student_id"))
            except (TypeError, ValueError) as exc:
                raise ValueError("Valid student_id is required for each entry.") from exc
            status = validate_status(entry.get("status", ""))
            normalized_rows.append((student_id, clean_date, status))

        with self._connect() as conn:
            # Verify all referenced students exist
            ids = list({row[0] for row in normalized_rows})
            placeholders = ",".join("?" for _ in ids)
            existing = conn.execute(
                f"SELECT id FROM students WHERE id IN ({placeholders})", ids
            ).fetchall()
            if len(existing) != len(ids):
                raise ValueError("One or more referenced students do not exist.")

            conn.executemany(
                """
                INSERT INTO attendance (student_id, attendance_date, status, marked_at)
                VALUES (?, ?, ?, datetime('now'))
                ON CONFLICT(student_id, attendance_date)
                DO UPDATE SET status = excluded.status, marked_at = datetime('now')
                """,
                normalized_rows,
            )

        present_saved = sum(1 for row in normalized_rows if row[2] == "Present")
        return {
            "date": clean_date,
            "saved_count": len(normalized_rows),
            "present_count": present_saved,
            "absent_count": len(normalized_rows) - present_saved,
        }

    def get_below_threshold(self, threshold: float = 75.0) -> list[dict[str, Any]]:
        """Return students who have at least 1 class recorded and percentage < threshold."""
        students = self.list_students()
        defaulters = [
            s for s in students if s["percentage"] is not None and s["percentage"] < threshold
        ]
        defaulters.sort(key=lambda s: (s["percentage"], s["roll_no"]))
        return defaulters

    def get_student_report_by_roll(self, roll_no: str) -> dict[str, Any] | None:
        cleaned = roll_no.strip()
        if not cleaned:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM students WHERE UPPER(roll_no) = UPPER(?)",
                (cleaned,),
            ).fetchone()
            if not row:
                return None
            student = self.get_student(row["id"])
            history_rows = conn.execute(
                """
                SELECT attendance_date, status, marked_at
                FROM attendance
                WHERE student_id = ?
                ORDER BY attendance_date DESC
                """,
                (row["id"],),
            ).fetchall()
        return {
            "student": student,
            "history": [dict(r) for r in history_rows],
        }

    def get_summary(self, target_date: str | None = None) -> dict[str, Any]:
        check_date = validate_date(target_date) if target_date else date.today().isoformat()
        students = self.list_students()
        tracked = [s for s in students if s["percentage"] is not None]
        avg_pct = (
            round(sum(s["percentage"] for s in tracked) / len(tracked), 2)
            if tracked
            else None
        )
        below_75 = [s for s in tracked if s["percentage"] < 75.0]

        with self._connect() as conn:
            today_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS marked_count,
                    COALESCE(SUM(CASE WHEN status = 'Present' THEN 1 ELSE 0 END), 0) AS present_count,
                    COALESCE(SUM(CASE WHEN status = 'Absent' THEN 1 ELSE 0 END), 0) AS absent_count
                FROM attendance
                WHERE attendance_date = ?
                """,
                (check_date,),
            ).fetchone()
            total_days_row = conn.execute(
                "SELECT COUNT(DISTINCT attendance_date) AS days_count FROM attendance"
            ).fetchone()

        return {
            "date": check_date,
            "total_students": len(students),
            "tracked_students": len(tracked),
            "average_percentage": avg_pct,
            "below_75_count": len(below_75),
            "above_or_equal_75_count": len(tracked) - len(below_75),
            "total_recorded_days": total_days_row["days_count"],
            "today_marked": today_row["marked_count"],
            "today_present": today_row["present_count"],
            "today_absent": today_row["absent_count"],
            "departments": self.list_departments(),
        }
