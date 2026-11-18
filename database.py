"""Open SQLite, create tables, and insert demo data once."""

import os
import sqlite3

from flask import current_app, g
from werkzeug.security import generate_password_hash


def get_db():
    """Return the database connection for this request."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(exception=None):
    """Close the connection when the request ends."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create the database file, tables, and sample rows."""
    database_path = current_app.config["DATABASE"]
    os.makedirs(os.path.dirname(database_path), exist_ok=True)

    db = sqlite3.connect(database_path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")

    schema_path = os.path.join(current_app.root_path, "schema.sql")
    with open(schema_path, encoding="utf-8") as schema_file:
        db.executescript(schema_file.read())

    # Timetable was intentionally removed from this project scope.
    db.execute("DROP TABLE IF EXISTS timetable")

    # Safely ensure admin_remark column in complaints
    complaint_cols = [col[1] for col in db.execute("PRAGMA table_info(complaints)").fetchall()]
    if "admin_remark" not in complaint_cols:
        db.execute("ALTER TABLE complaints ADD COLUMN admin_remark TEXT")

    existing_users = db.execute("SELECT COUNT(*) AS total FROM users").fetchone()["total"]
    if existing_users == 0:
        _insert_sample_data(db)

    _ensure_extended_sample_data(db)

    db.commit()
    db.close()


def _ensure_extended_sample_data(db):
    """Ensure all required student, attendance, assignment, and library records exist."""
    admin_row = db.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1").fetchone()
    student_row = db.execute("SELECT id FROM users WHERE role = 'student' LIMIT 1").fetchone()

    if not admin_row or not student_row:
        return

    admin_id = admin_row["id"]
    student_id = student_row["id"]

    # 1. Student Profile
    profile_count = db.execute("SELECT COUNT(*) AS total FROM student_profiles WHERE user_id = ?", (student_id,)).fetchone()["total"]
    if profile_count == 0:
        db.execute(
            """
            INSERT INTO student_profiles (user_id, roll_number, department, semester, phone, address, blood_group)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student_id,
                "BCA-2024-042",
                "Department of Computer Applications (BCA)",
                "Semester 3",
                "+91 98765 43210",
                "Room 304, Campus Hostel Block B",
                "O+",
            ),
        )

    # 2. Attendance records
    att_count = db.execute("SELECT COUNT(*) AS total FROM attendance WHERE student_id = ?", (student_id,)).fetchone()["total"]
    if att_count == 0:
        subjects_data = [
            ("Python Programming", 34, 30),
            ("Database Management Systems", 32, 28),
            ("Computer Networks", 30, 24),
            ("Mathematics", 28, 19),      # Below 75% for testing threshold warning
            ("Digital Electronics", 26, 23),
            ("Soft Skills", 16, 15),
        ]
        db.executemany(
            """
            INSERT INTO attendance (student_id, subject, total_classes, attended_classes)
            VALUES (?, ?, ?, ?)
            """,
            [(student_id, subj, total, attended) for subj, total, attended in subjects_data],
        )

    # 4. Assignments & Submissions
    assign_count = db.execute("SELECT COUNT(*) AS total FROM assignments").fetchone()["total"]
    if assign_count == 0:
        assignments = [
            (
                "Database Management Systems",
                "Relational Schema Normalization & SQL Queries",
                "Design a 3NF relational database schema for the campus clinic portal and write 10 analytical SQL queries using subqueries, JOINs, and GROUP BY.",
                "2026-11-26",
                100,
                admin_id,
            ),
            (
                "Python Programming",
                "Flask MVC Web Application Mini-Project",
                "Build a complete web app with user authentication, database persistence using SQLite, and responsive CSS.",
                "2026-11-30",
                100,
                admin_id,
            ),
            (
                "Computer Networks",
                "Packet Tracer Subnetting & Routing Lab",
                "Configure three departmental VLANs with inter-VLAN routing and verify ping connectivity across the switches.",
                "2026-12-05",
                50,
                admin_id,
            ),
            (
                "Mathematics",
                "Graph Theory & Shortest Path Proofs",
                "Complete problems on Dijkstra algorithm and proof of minimum spanning tree properties from Unit 3.",
                "2026-11-12",
                50,
                admin_id,
            ),
        ]
        db.executemany(
            """
            INSERT INTO assignments (subject, title, description, due_date, max_marks, created_by)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            assignments,
        )

        db.execute(
            """
            INSERT INTO assignment_submissions (assignment_id, student_id, status, submission_text, marks_obtained, submitted_at)
            VALUES (?, ?, 'Graded', ?, 92, '2026-11-10 14:30:00')
            """,
            (1, student_id, "ER diagrams and SQL query scripts committed to student repository."),
        )
        db.execute(
            """
            INSERT INTO assignment_submissions (assignment_id, student_id, status, submission_text, marks_obtained, submitted_at)
            VALUES (?, ?, 'Submitted', ?, NULL, '2026-11-11 18:20:00')
            """,
            (4, student_id, "Hard copy solution submitted to the Mathematics department desk."),
        )

    # 5. Library books & loans
    books_count = db.execute("SELECT COUNT(*) AS total FROM library_books").fetchone()["total"]
    if books_count == 0:
        books = [
            ("Python Crash Course (3rd Edition)", "Eric Matthes", "978-1718502703", "Programming", 6, 5),
            ("Database System Concepts (7th Edition)", "Abraham Silberschatz", "978-0078022159", "Database", 5, 2),
            ("Computer Networking: A Top-Down Approach", "James Kurose & Keith Ross", "978-0133594140", "Networks", 4, 3),
            ("Introduction to Algorithms (4th Edition)", "Thomas H. Cormen", "978-0262046305", "Algorithms", 4, 4),
            ("Clean Code: A Handbook of Agile Software Craftsmanship", "Robert C. Martin", "978-0132350884", "Software Engineering", 3, 2),
            ("Operating System Concepts", "Abraham Silberschatz & Peter Galvin", "978-1118063330", "Operating Systems", 5, 4),
        ]
        db.executemany(
            """
            INSERT INTO library_books (title, author, isbn, category, total_copies, available_copies)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            books,
        )

        db.execute(
            """
            INSERT INTO book_loans (book_id, student_id, issue_date, due_date, return_date, status)
            VALUES (2, ?, '2026-11-05', '2026-11-25', NULL, 'Issued')
            """,
            (student_id,),
        )
        db.execute(
            """
            INSERT INTO book_loans (book_id, student_id, issue_date, due_date, return_date, status)
            VALUES (1, ?, '2026-10-12', '2026-10-27', '2026-10-26', 'Returned')
            """,
            (student_id,),
        )

    # 6. Set sample admin remarks on existing complaints if empty
    db.execute(
        """
        UPDATE complaints
        SET admin_remark = 'IT support scheduled technician visit for Monday 10:00 AM.'
        WHERE id = 1 AND admin_remark IS NULL
        """
    )
    db.execute(
        """
        UPDATE complaints
        SET admin_remark = 'Replacement dual-band Wi-Fi access point installed and verified.'
        WHERE id = 2 AND admin_remark IS NULL
        """
    )
    db.execute(
        """
        UPDATE complaints
        SET admin_remark = '12 additional dining tables and 48 benches installed in the hall annex.'
        WHERE id = 3 AND admin_remark IS NULL
        """
    )


def _insert_sample_data(db):
    """Insert the demo admin, one student, and sample campus records."""
    admin_email = os.environ.get("ADMIN_EMAIL", "admin@campusconnect.edu")
    admin_password = os.environ.get("ADMIN_PASSWORD", "Admin@123")
    student_email = os.environ.get("DEMO_STUDENT_EMAIL", "student@campusconnect.edu")
    student_password = os.environ.get("DEMO_STUDENT_PASSWORD", "Student@123")

    db.execute(
        """
        INSERT INTO users (name, email, password_hash, role, created_at)
        VALUES (?, ?, ?, 'admin', '2026-11-01 09:00:00')
        """,
        ("Campus Admin", admin_email, generate_password_hash(admin_password)),
    )
    db.execute(
        """
        INSERT INTO users (name, email, password_hash, role, created_at)
        VALUES (?, ?, ?, 'student', '2026-11-02 10:30:00')
        """,
        ("Riya Sharma", student_email, generate_password_hash(student_password)),
    )

    admin_id = db.execute(
        "SELECT id FROM users WHERE email = ?",
        (admin_email,),
    ).fetchone()["id"]
    student_id = db.execute(
        "SELECT id FROM users WHERE email = ?",
        (student_email,),
    ).fetchone()["id"]

    notices = [
        (
            "Mid-Semester Examination Schedule",
            "The mid-semester examinations for BCA Semester 3 begin on 1 December 2026. "
            "The detailed seating plan will be published on the notice board one week before the first paper.",
            "2026-11-10 09:00:00",
            admin_id,
        ),
        (
            "Library Timing Update",
            "From 17 November 2026 the library will remain open from 8:00 AM to 7:00 PM on weekdays "
            "and from 9:00 AM to 1:00 PM on Saturdays.",
            "2026-11-12 11:15:00",
            admin_id,
        ),
        (
            "College Foundation Day",
            "The college will remain closed on 21 November 2026 for Foundation Day. "
            "Regular classes resume on 23 November 2026.",
            "2026-11-14 08:45:00",
            admin_id,
        ),
        (
            "Web Development Workshop",
            "The Department of Computer Applications is conducting a workshop on HTML, CSS, and Flask "
            "on 25 November 2026 in Lab 1. Seats are limited to 40 students.",
            "2026-11-16 14:00:00",
            admin_id,
        ),
    ]
    db.executemany(
        """
        INSERT INTO notices (title, description, created_at, updated_at, created_by)
        VALUES (?, ?, ?, ?, ?)
        """,
        [(title, description, created_at, created_at, created_by) for title, description, created_at, created_by in notices],
    )

    events = [
        (
            "Blood Donation Camp",
            "A voluntary blood donation camp organised with the city hospital. "
            "Students should carry their college identity card.",
            "2026-11-28",
            "Medical Room",
            "2026-11-08 10:00:00",
        ),
        (
            "Annual Sports Day",
            "Track and field events, along with inter-department team games, will be held on the college ground.",
            "2026-12-05",
            "College Ground",
            "2026-11-09 10:00:00",
        ),
        (
            "Tech Fest: CodeSprint",
            "A one-day coding contest for BCA students. Problem statements will be shared at the venue.",
            "2026-12-18",
            "Seminar Hall",
            "2026-11-11 10:00:00",
        ),
        (
            "Alumni Meet",
            "Former students will share internship and placement experiences with the current batches.",
            "2027-01-10",
            "Auditorium",
            "2026-11-15 10:00:00",
        ),
    ]
    db.executemany(
        """
        INSERT INTO events (name, description, event_date, venue, created_at, created_by)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [(*row, admin_id) for row in events],
    )

    complaints = [
        (
            student_id,
            "Classroom",
            "Projector not working in Room 201",
            "The ceiling projector in Room 201 does not power on. Monday theory classes are affected.",
            "Pending",
            "2026-11-15 09:20:00",
        ),
        (
            student_id,
            "Library",
            "Slow Wi-Fi in the reading hall",
            "The library Wi-Fi disconnects every few minutes, so online journal access is unreliable.",
            "In Progress",
            "2026-11-13 16:40:00",
        ),
        (
            student_id,
            "Canteen",
            "Not enough seating at lunch",
            "Students wait outside during the 12:30 PM break because indoor tables are full.",
            "Resolved",
            "2026-11-06 13:05:00",
        ),
    ]
    db.executemany(
        """
        INSERT INTO complaints (
            user_id, category, title, description, status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [(user_id, category, title, description, status, created_at, created_at) for user_id, category, title, description, status, created_at in complaints],
    )
