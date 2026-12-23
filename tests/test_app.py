"""Automated tests for the Student Attendance Management System."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_server
from db import AttendanceDB, classes_needed_for_75, safe_absences_for_75


class AttendanceDBTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test.db"
        self.db = AttendanceDB(self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_student_crud_and_duplicate_rejection(self) -> None:
        s1 = self.db.add_student(
            {"roll_no": "22cse101", "name": "Ravi Kumar", "department": "CSE", "year": 2}
        )
        self.assertEqual(s1["roll_no"], "22CSE101")
        self.assertIsNone(s1["percentage"])

        # Case-insensitive duplicate rejected
        with self.assertRaises(ValueError):
            self.db.add_student(
                {"roll_no": "22CSE101", "name": "Duplicate", "department": "CSE", "year": 2}
            )

        updated = self.db.update_student(
            s1["id"],
            {"roll_no": "22CSE101", "name": "Ravi K.", "department": "IT", "year": 3},
        )
        self.assertEqual(updated["name"], "Ravi K.")
        self.assertEqual(updated["department"], "IT")
        self.assertEqual(updated["year"], 3)

        self.assertTrue(self.db.delete_student(s1["id"]))
        self.assertIsNone(self.db.get_student(s1["id"]))

    def test_attendance_percentage_and_below_75(self) -> None:
        s_safe = self.db.add_student(
            {"roll_no": "S1", "name": "Safe Student", "department": "CSE", "year": 1}
        )
        s_low = self.db.add_student(
            {"roll_no": "S2", "name": "Low Student", "department": "CSE", "year": 1}
        )
        s_untracked = self.db.add_student(
            {"roll_no": "S3", "name": "New Student", "department": "CSE", "year": 1}
        )

        # 4 days: S1 = 3/4 (75.0%), S2 = 2/4 (50.0%)
        statuses = [
            ("2026-12-01", "Present", "Present"),
            ("2026-12-02", "Present", "Present"),
            ("2026-12-03", "Present", "Absent"),
            ("2026-12-04", "Absent", "Absent"),
        ]
        for day, st1, st2 in statuses:
            self.db.mark_attendance(
                day,
                [
                    {"student_id": s_safe["id"], "status": st1},
                    {"student_id": s_low["id"], "status": st2},
                ],
            )

        # Re-marking same date updates instead of duplicating
        self.db.mark_attendance(
            "2026-12-04", [{"student_id": s_low["id"], "status": "Absent"}]
        )

        safe_after = self.db.get_student(s_safe["id"])
        low_after = self.db.get_student(s_low["id"])
        self.assertEqual(safe_after["total_classes"], 4)
        self.assertEqual(safe_after["percentage"], 75.0)
        self.assertFalse(safe_after["is_below_75"])

        self.assertEqual(low_after["total_classes"], 4)
        self.assertEqual(low_after["percentage"], 50.0)
        self.assertTrue(low_after["is_below_75"])
        self.assertEqual(low_after["classes_needed"], 4)  # (2+4)/(4+4) = 75%

        below = self.db.get_below_threshold(75.0)
        self.assertEqual([s["roll_no"] for s in below], ["S2"])
        self.assertIsNone(self.db.get_student(s_untracked["id"])["percentage"])

        # Cascade delete removes attendance records cleanly
        self.db.delete_student(s_low["id"])
        self.assertEqual(self.db.get_below_threshold(75.0), [])

    def test_recovery_and_safe_absence_math(self) -> None:
        self.assertEqual(classes_needed_for_75(0, 0), 0)
        self.assertEqual(classes_needed_for_75(3, 4), 0)
        self.assertEqual(classes_needed_for_75(2, 4), 4)
        self.assertEqual(classes_needed_for_75(7, 12), 8)  # (7+8)/(12+8)=15/20=75%
        self.assertEqual(safe_absences_for_75(10, 10), 3)  # 10/13=76.9%, 10/14=71.4%
        self.assertEqual(safe_absences_for_75(6, 10), 0)


class AttendanceAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        db_path = Path(self._tmp.name) / "api.db"
        self.server, self.db = create_server(
            host="127.0.0.1", port=0, db_path=db_path, seed=True
        )
        port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._tmp.cleanup()

    def _request(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = Request(
            f"{self.base_url}{path}",
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        with urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_api_flow(self) -> None:
        status, summary = self._request("GET", "/api/summary")
        self.assertEqual(status, 200)
        self.assertEqual(summary["total_students"], 10)
        self.assertGreater(summary["below_75_count"], 0)

        # Add student
        status, created = self._request(
            "POST",
            "/api/students",
            {"roll_no": "22IT099", "name": "Test Student", "department": "IT", "year": 2},
        )
        self.assertEqual(status, 201)
        sid = created["student"]["id"]

        # Mark attendance
        status, saved = self._request(
            "POST",
            "/api/attendance",
            {
                "date": "2026-12-20",
                "records": [{"student_id": sid, "status": "Present"}],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(saved["present_count"], 1)

        # Portal lookup
        status, report = self._request("GET", "/api/portal/22IT099")
        self.assertEqual(status, 200)
        self.assertEqual(report["student"]["percentage"], 100.0)
        self.assertEqual(len(report["history"]), 1)

        # CSV export
        with urlopen(f"{self.base_url}/api/reports/export.csv?below75=1") as resp:
            csv_text = resp.read().decode("utf-8")
            self.assertIn("Roll No,Name,Department", csv_text)

        # Invalid roll returns 404
        with self.assertRaises(HTTPError) as ctx:
            self._request("GET", "/api/portal/DOESNOTEXIST")
        self.assertEqual(ctx.exception.code, 404)
        ctx.exception.close()

        # Delete student
        status, deleted = self._request("DELETE", f"/api/students/{sid}")
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])


if __name__ == "__main__":
    unittest.main()
