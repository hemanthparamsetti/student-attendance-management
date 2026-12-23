"""Zero-dependency HTTP server and REST API for Student Attendance Management."""

from __future__ import annotations

import argparse
import csv
import io
import json
import mimetypes
import re
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from db import DEFAULT_DB_PATH, AttendanceDB

STATIC_DIR = Path(__file__).resolve().parent / "static"


def make_handler(db: AttendanceDB):
    """Create a request handler class bound to the given AttendanceDB instance."""

    class AttendanceHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            # Keep console output clean and readable
            return

        # ---- Response Helpers ----

        def _send_json(self, payload: Any, status: int = 200) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_error_json(self, message: str, status: int = 400) -> None:
            self._send_json({"error": message}, status=status)

        def _read_json_body(self) -> dict[str, Any]:
            length_str = self.headers.get("Content-Length", "0")
            try:
                length = int(length_str)
            except ValueError as exc:
                raise ValueError("Invalid Content-Length header.") from exc
            if length <= 0:
                return {}
            if length > 2 * 1024 * 1024:
                raise ValueError("Request payload too large.")
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("Invalid JSON request body.") from exc
            if not isinstance(data, dict):
                raise ValueError("JSON body must be an object.")
            return data

        def _serve_static(self, req_path: str) -> None:
            rel = "index.html" if req_path in ("/", "") else req_path.lstrip("/")
            static_root = STATIC_DIR.resolve()
            file_path = (static_root / rel).resolve()
            # Prevent path traversal
            if static_root not in file_path.parents and file_path != static_root:
                self._send_error_json("Forbidden", status=403)
                return
            if not file_path.is_file():
                # SPA fallback for non-API routes without file extension
                if "." not in Path(rel).name:
                    file_path = static_root / "index.html"
                else:
                    self._send_error_json("File not found", status=404)
                    return

            content_type, _ = mimetypes.guess_type(str(file_path))
            data = file_path.read_bytes()
            self.send_response(200)
            self.send_header(
                "Content-Type",
                f"{content_type or 'application/octet-stream'}; charset=utf-8"
                if (content_type or "").startswith(("text/", "application/javascript"))
                else (content_type or "application/octet-stream"),
            )
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_csv_export(self, below_only: bool = False) -> None:
            rows = db.get_below_threshold(75.0) if below_only else db.list_students()
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(
                [
                    "Roll No",
                    "Name",
                    "Department",
                    "Year",
                    "Present",
                    "Absent",
                    "Total Classes",
                    "Attendance %",
                    "Status",
                    "Classes Needed for 75%",
                ]
            )
            for s in rows:
                pct = "N/A" if s["percentage"] is None else f"{s['percentage']:.2f}"
                status = (
                    "No Classes"
                    if s["percentage"] is None
                    else ("Below 75%" if s["is_below_75"] else "Eligible")
                )
                writer.writerow(
                    [
                        s["roll_no"],
                        s["name"],
                        s["department"],
                        s["year"],
                        s["present_count"],
                        s["absent_count"],
                        s["total_classes"],
                        pct,
                        status,
                        s["classes_needed"],
                    ]
                )

            payload = buffer.getvalue().encode("utf-8")
            filename = (
                "below_75_attendance_report.csv"
                if below_only
                else "all_students_attendance_report.csv"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header(
                "Content-Disposition", f'attachment; filename="{filename}"'
            )
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        # ---- HTTP Methods ----

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            try:
                if path == "/api/summary":
                    target_date = qs.get("date", [None])[0]
                    self._send_json(db.get_summary(target_date))
                    return

                if path == "/api/students":
                    search = qs.get("search", [""])[0]
                    department = qs.get("department", [""])[0]
                    year_raw = qs.get("year", [""])[0].strip()
                    year = int(year_raw) if year_raw else None
                    self._send_json({"students": db.list_students(search, department, year)})
                    return

                student_match = re.fullmatch(r"/api/students/(\d+)", path)
                if student_match:
                    student = db.get_student(int(student_match.group(1)))
                    if not student:
                        self._send_error_json("Student not found.", status=404)
                        return
                    self._send_json({"student": student})
                    return

                if path == "/api/attendance":
                    att_date = qs.get("date", [date.today().isoformat()])[0]
                    self._send_json(
                        {
                            "date": att_date,
                            "records": db.get_attendance_for_date(att_date),
                        }
                    )
                    return

                if path == "/api/reports/below-75":
                    threshold_raw = qs.get("threshold", ["75"])[0]
                    threshold = float(threshold_raw)
                    self._send_json(
                        {
                            "threshold": threshold,
                            "students": db.get_below_threshold(threshold),
                        }
                    )
                    return

                if path == "/api/reports/export.csv":
                    below_only = qs.get("below75", ["0"])[0] in ("1", "true", "yes")
                    self._send_csv_export(below_only=below_only)
                    return

                lookup_match = re.fullmatch(r"/api/portal/(.+)", path)
                if lookup_match:
                    roll_no = unquote(lookup_match.group(1))
                    report = db.get_student_report_by_roll(roll_no)
                    if not report:
                        self._send_error_json(
                            f"No student found with roll number '{roll_no}'.",
                            status=404,
                        )
                        return
                    self._send_json(report)
                    return

                if path.startswith("/api/"):
                    self._send_error_json("Endpoint not found.", status=404)
                    return

                self._serve_static(path)
            except ValueError as exc:
                self._send_error_json(str(exc), status=400)
            except Exception as exc:  # pragma: no cover - defensive fallback
                self._send_error_json(f"Server error: {exc}", status=500)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            try:
                body = self._read_json_body()
                if path == "/api/students":
                    student = db.add_student(body)
                    self._send_json({"student": student}, status=201)
                    return

                if path == "/api/attendance":
                    att_date = str(body.get("date", date.today().isoformat()))
                    records = body.get("records", [])
                    result = db.mark_attendance(att_date, records)
                    self._send_json(result, status=200)
                    return

                self._send_error_json("Endpoint not found.", status=404)
            except ValueError as exc:
                self._send_error_json(str(exc), status=400)
            except Exception as exc:  # pragma: no cover
                self._send_error_json(f"Server error: {exc}", status=500)

        def do_PUT(self) -> None:
            parsed = urlparse(self.path)
            student_match = re.fullmatch(r"/api/students/(\d+)", parsed.path)
            if not student_match:
                self._send_error_json("Endpoint not found.", status=404)
                return

            try:
                body = self._read_json_body()
                student = db.update_student(int(student_match.group(1)), body)
                if not student:
                    self._send_error_json("Student not found.", status=404)
                    return
                self._send_json({"student": student})
            except ValueError as exc:
                self._send_error_json(str(exc), status=400)
            except Exception as exc:  # pragma: no cover
                self._send_error_json(f"Server error: {exc}", status=500)

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            student_match = re.fullmatch(r"/api/students/(\d+)", parsed.path)
            if not student_match:
                self._send_error_json("Endpoint not found.", status=404)
                return

            deleted = db.delete_student(int(student_match.group(1)))
            if not deleted:
                self._send_error_json("Student not found.", status=404)
                return
            self._send_json({"deleted": True})

    return AttendanceHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    db_path: str | Path = DEFAULT_DB_PATH,
    seed: bool = True,
) -> tuple[ThreadingHTTPServer, AttendanceDB]:
    db = AttendanceDB(db_path)
    if seed:
        db.seed_if_empty()
    server = ThreadingHTTPServer((host, port), make_handler(db))
    return server, db


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Student Attendance Management System (Python + SQLite)"
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on (default: 8000)")
    parser.add_argument("--no-seed", action="store_true", help="Do not insert sample data if DB is empty")
    parser.add_argument("--no-browser", action="store_true", help="Do not automatically open browser")
    args = parser.parse_args()

    server, _ = create_server(host=args.host, port=args.port, seed=not args.no_seed)
    url = f"http://{args.host}:{args.port}"
    print(f"Student Attendance Management System running at {url}")
    print("Press Ctrl+C to stop.")

    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
