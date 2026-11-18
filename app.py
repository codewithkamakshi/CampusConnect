"""CampusConnect Flask application."""

import functools
import os
import hmac
import secrets
from datetime import datetime

from flask import (
    Flask,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from database import close_db, get_db, init_db

app = Flask(__name__, instance_relative_config=True)
os.makedirs(app.instance_path, exist_ok=True)

# Keep sessions valid between restarts without shipping a predictable secret.
_secret_path = os.path.join(app.instance_path, ".secret_key")
if not os.environ.get("SECRET_KEY") and not os.path.exists(_secret_path):
    with open(_secret_path, "w", encoding="utf-8") as secret_file:
        secret_file.write(os.urandom(32).hex())
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or open(_secret_path, encoding="utf-8").read().strip()
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)
app.config["DATABASE"] = os.path.join(app.instance_path, "campusconnect.db")
app.config["COLLEGE_NAME"] = os.environ.get("COLLEGE_NAME", "CampusConnect")

app.teardown_appcontext(close_db)


def csrf_token():
    """Return a per-session token used to protect state-changing forms."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def protect_post_requests():
    """Reject cross-site form submissions without the session token."""
    if request.method == "POST":
        expected = session.get("_csrf_token", "")
        supplied = request.form.get("csrf_token", "")
        if not expected or not supplied or not hmac.compare_digest(expected, supplied):
            from flask import abort
            abort(400, description="Your form session expired. Reload the page and try again.")

_MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)


@app.template_filter("pretty_date")
def pretty_date(value):
    """Turn a stored date into a label such as 10 Nov 2026."""
    if not value:
        return ""
    text = str(value)
    parsed = None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(text, fmt)
            break
        except ValueError:
            continue
    if parsed is None:
        return text
    return f"{parsed.day:02d} {_MONTHS[parsed.month - 1]} {parsed.year}"


@app.context_processor
def inject_globals():
    """Make the college name and user state available in every template."""
    return {
        "college_name": app.config["COLLEGE_NAME"],
        "current_user": {
            "id": session.get("user_id"),
            "name": session.get("user_name"),
            "role": session.get("user_role"),
            "email": session.get("user_email"),
        }
        if session.get("user_id")
        else None,
    }


def login_required(view):
    """Ensure user is logged in before accessing view."""
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        if session.get("user_id") is None:
            flash("Please sign in to access this page.", "error")
            return redirect(url_for("login"))
        return view(**kwargs)
    return wrapped_view


def admin_required(view):
    """Ensure current user is an administrator."""
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        if session.get("user_id") is None:
            flash("Please sign in with administrator credentials.", "error")
            return redirect(url_for("login"))
        if session.get("user_role") != "admin":
            flash("Access denied. Administrator privileges required.", "error")
            return redirect(url_for("home"))
        return view(**kwargs)
    return wrapped_view


def student_required(view):
    """Ensure current user is a student."""
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        if session.get("user_id") is None:
            flash("Please sign in with student credentials.", "error")
            return redirect(url_for("login"))
        if session.get("user_role") != "student":
            flash("This page is reserved for enrolled students.", "error")
            return redirect(url_for("home"))
        return view(**kwargs)
    return wrapped_view


with app.app_context():
    init_db()


# -----------------------------------------------------------------------------
# Public & Authentication Routes
# -----------------------------------------------------------------------------

@app.route("/")
def home():
    """Public landing page. Reads live notices and events."""
    db = get_db()
    notices = db.execute(
        """
        SELECT title, description, created_at
        FROM notices
        ORDER BY created_at DESC
        LIMIT 4
        """
    ).fetchall()
    events = db.execute(
        """
        SELECT name, description, event_date, venue
        FROM events
        ORDER BY event_date ASC
        LIMIT 4
        """
    ).fetchall()
    notice_count = db.execute("SELECT COUNT(*) AS total FROM notices").fetchone()["total"]
    event_count = db.execute("SELECT COUNT(*) AS total FROM events").fetchone()["total"]
    return render_template(
        "index.html",
        notices=notices,
        events=events,
        notice_count=notice_count,
        event_count=event_count,
    )


@app.route("/notices")
def notices_view():
    """Full notices & announcements archive."""
    db = get_db()
    notices = db.execute(
        "SELECT id, title, description, created_at FROM notices ORDER BY created_at DESC"
    ).fetchall()
    return render_template("notices.html", notices=notices)


@app.route("/login", methods=["GET", "POST"])
def login():
    """User authentication for Students and Administrators."""
    if session.get("user_id"):
        if session.get("user_role") == "admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("student_dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        db = get_db()
        user = db.execute("SELECT * FROM users WHERE LOWER(email) = ?", (email,)).fetchone()

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            session["user_email"] = user["email"]
            session["user_role"] = user["role"]
            flash(f"Welcome back, {user['name']}!", "success")

            if user["role"] == "admin":
                return redirect(url_for("admin_dashboard"))
            return redirect(url_for("student_dashboard"))

        flash("Invalid email or password. Please try again.", "error")

    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    """New student self-registration."""
    if session.get("user_id"):
        return redirect(url_for("student_dashboard"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        roll_number = request.form.get("roll_number", "").strip().upper()
        department = request.form.get("department", "").strip()
        semester = request.form.get("semester", "Semester 3").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not name or not email or not roll_number or not password:
            flash("Please fill in all required fields.", "error")
            return render_template("register.html")

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("register.html")

        if len(password) < 6:
            flash("Password must be at least 6 characters.", "error")
            return render_template("register.html")

        db = get_db()
        existing_email = db.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone()
        if existing_email:
            flash("An account with this email address already exists.", "error")
            return render_template("register.html")

        existing_roll = db.execute("SELECT id FROM student_profiles WHERE roll_number = ?", (roll_number,)).fetchone()
        if existing_roll:
            flash("A student with this roll number is already registered.", "error")
            return render_template("register.html")

        # Create user account
        cursor = db.execute(
            """
            INSERT INTO users (name, email, password_hash, role)
            VALUES (?, ?, ?, 'student')
            """,
            (name, email, generate_password_hash(password)),
        )
        new_user_id = cursor.lastrowid

        # Create linked profile
        db.execute(
            """
            INSERT INTO student_profiles (user_id, roll_number, department, semester)
            VALUES (?, ?, ?, ?)
            """,
            (new_user_id, roll_number, department, semester),
        )

        # Seed initial attendance subjects for student
        default_subjects = [
            ("Python Programming", 30, 26),
            ("Database Management Systems", 28, 25),
            ("Computer Networks", 28, 22),
            ("Mathematics", 24, 20),
            ("Digital Electronics", 24, 21),
            ("Soft Skills", 16, 15),
        ]
        db.executemany(
            """
            INSERT INTO attendance (student_id, subject, total_classes, attended_classes)
            VALUES (?, ?, ?, ?)
            """,
            [(new_user_id, subj, total, attended) for subj, total, attended in default_subjects],
        )

        db.commit()

        session.clear()
        session["user_id"] = new_user_id
        session["user_name"] = name
        session["user_email"] = email
        session["user_role"] = "student"

        flash("Registration successful! Welcome to CampusConnect.", "success")
        return redirect(url_for("student_dashboard"))

    return render_template("register.html")


@app.route("/logout")
def logout():
    """Clear session and sign user out."""
    session.clear()
    flash("You have been signed out safely.", "success")
    return redirect(url_for("home"))


# -----------------------------------------------------------------------------
# Student Portal Routes
# -----------------------------------------------------------------------------

@app.route("/student/dashboard")
@login_required
@student_required
def student_dashboard():
    """Personalized student portal home screen."""
    db = get_db()
    student_id = session["user_id"]

    user = db.execute("SELECT * FROM users WHERE id = ?", (student_id,)).fetchone()
    profile = db.execute("SELECT * FROM student_profiles WHERE user_id = ?", (student_id,)).fetchone()

    # Calculate overall attendance
    att_stats = db.execute(
        """
        SELECT SUM(total_classes) AS total_cond, SUM(attended_classes) AS total_att
        FROM attendance
        WHERE student_id = ?
        """,
        (student_id,),
    ).fetchone()
    total_cond = att_stats["total_cond"] or 0
    total_att = att_stats["total_att"] or 0
    overall_attendance = (total_att / total_cond * 100) if total_cond > 0 else 100.0

    # Pending assignments count
    all_assign_count = db.execute("SELECT COUNT(*) AS total FROM assignments").fetchone()["total"]
    submitted_count = db.execute(
        "SELECT COUNT(*) AS total FROM assignment_submissions WHERE student_id = ?",
        (student_id,),
    ).fetchone()["total"]
    pending_assignments_count = max(0, all_assign_count - submitted_count)

    # Active complaints count
    active_complaints_count = db.execute(
        """
        SELECT COUNT(*) AS total
        FROM complaints
        WHERE user_id = ? AND status IN ('Pending', 'In Progress')
        """,
        (student_id,),
    ).fetchone()["total"]

    # Recent notices
    recent_notices = db.execute(
        "SELECT id, title, description, created_at FROM notices ORDER BY created_at DESC LIMIT 3"
    ).fetchall()

    return render_template(
        "student/dashboard.html",
        user=user,
        profile=profile,
        overall_attendance=overall_attendance,
        pending_assignments_count=pending_assignments_count,
        active_complaints_count=active_complaints_count,
        recent_notices=recent_notices,
    )


@app.route("/student/profile", methods=["GET", "POST"])
@login_required
@student_required
def student_profile():
    """View and update student personal/contact records."""
    db = get_db()
    student_id = session["user_id"]

    if request.method == "POST":
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        blood_group = request.form.get("blood_group", "").strip()

        # Update profile
        db.execute(
            """
            UPDATE student_profiles
            SET phone = ?, address = ?, blood_group = ?
            WHERE user_id = ?
            """,
            (phone, address, blood_group, student_id),
        )
        db.commit()
        flash("Your profile details have been updated successfully.", "success")
        return redirect(url_for("student_profile"))

    user = db.execute("SELECT * FROM users WHERE id = ?", (student_id,)).fetchone()
    profile = db.execute("SELECT * FROM student_profiles WHERE user_id = ?", (student_id,)).fetchone()
    return render_template("student/profile.html", user=user, profile=profile)


@app.route("/student/attendance")
@login_required
@student_required
def attendance_view():
    """Subject-wise attendance breakdown and exam eligibility."""
    db = get_db()
    student_id = session["user_id"]

    records = db.execute(
        """
        SELECT subject, total_classes, attended_classes
        FROM attendance
        WHERE student_id = ?
        ORDER BY subject
        """,
        (student_id,),
    ).fetchall()

    total_classes = sum(r["total_classes"] for r in records)
    total_attended = sum(r["attended_classes"] for r in records)
    overall_percentage = (total_attended / total_classes * 100) if total_classes > 0 else 0.0

    return render_template(
        "student/attendance.html",
        records=records,
        total_classes=total_classes,
        total_attended=total_attended,
        overall_percentage=overall_percentage,
    )


@app.route("/student/assignments")
@login_required
@student_required
def assignments_view():
    """View course assignments and evaluation statuses."""
    db = get_db()
    student_id = session["user_id"]

    assignments = db.execute(
        """
        SELECT
            a.id,
            a.subject,
            a.title,
            a.description,
            a.due_date,
            a.max_marks,
            s.status AS submission_status,
            s.submission_text,
            s.marks_obtained,
            s.submitted_at
        FROM assignments a
        LEFT JOIN assignment_submissions s
            ON a.id = s.assignment_id AND s.student_id = ?
        ORDER BY a.due_date ASC
        """,
        (student_id,),
    ).fetchall()

    return render_template("student/assignments.html", assignments=assignments)


@app.route("/student/assignments/<int:assignment_id>/submit", methods=["POST"])
@login_required
@student_required
def submit_assignment(assignment_id):
    """Submit coursework solution or link."""
    db = get_db()
    student_id = session["user_id"]
    submission_text = request.form.get("submission_text", "").strip()

    if not submission_text:
        flash("Submission text or link cannot be empty.", "error")
        return redirect(url_for("assignments_view"))
    if len(submission_text) > 5000:
        flash("Submission must be 5000 characters or fewer.", "error")
        return redirect(url_for("assignments_view"))

    assignment = db.execute("SELECT id FROM assignments WHERE id = ?", (assignment_id,)).fetchone()
    if not assignment:
        flash("Assignment was not found.", "error")
        return redirect(url_for("assignments_view"))

    db.execute(
        """
        INSERT INTO assignment_submissions (assignment_id, student_id, status, submission_text, submitted_at)
        VALUES (?, ?, 'Submitted', ?, CURRENT_TIMESTAMP)
        ON CONFLICT(assignment_id, student_id)
        DO UPDATE SET
            status = 'Submitted',
            submission_text = excluded.submission_text,
            submitted_at = CURRENT_TIMESTAMP
        """,
        (assignment_id, student_id, submission_text),
    )
    db.commit()
    flash("Assignment submitted successfully for instructor evaluation!", "success")
    return redirect(url_for("assignments_view"))


@app.route("/student/library")
@login_required
@student_required
def library_view():
    """Browse library textbooks catalog and view personal book loans."""
    db = get_db()
    student_id = session["user_id"]

    loans = db.execute(
        """
        SELECT
            b.title,
            b.author,
            b.isbn,
            l.issue_date,
            l.due_date,
            l.return_date,
            l.status
        FROM book_loans l
        JOIN library_books b ON l.book_id = b.id
        WHERE l.student_id = ?
        ORDER BY l.issue_date DESC
        """,
        (student_id,),
    ).fetchall()

    books = db.execute(
        """
        SELECT title, author, isbn, category, total_copies, available_copies
        FROM library_books
        ORDER BY category, title
        """
    ).fetchall()

    return render_template("student/library.html", loans=loans, books=books)


@app.route("/student/complaints")
@login_required
@student_required
def complaints_view():
    """View student filed complaints and track administrative progress."""
    db = get_db()
    student_id = session["user_id"]

    complaints = db.execute(
        """
        SELECT id, category, title, description, status, admin_remark, created_at, updated_at
        FROM complaints
        WHERE user_id = ?
        ORDER BY created_at DESC
        """,
        (student_id,),
    ).fetchall()

    return render_template("student/complaints.html", complaints=complaints)


@app.route("/student/complaints/new", methods=["GET", "POST"])
@login_required
@student_required
def new_complaint():
    """File a new grievance with the administration."""
    if request.method == "POST":
        category = request.form.get("category", "").strip()
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        student_id = session["user_id"]

        valid_categories = {"Infrastructure", "Classroom", "Library", "Canteen", "Other"}
        if category not in valid_categories or not title or not description:
            flash("Choose a valid category and complete all complaint fields.", "error")
            return render_template("student/new_complaint.html")
        if len(title) > 150 or len(description) > 3000:
            flash("Keep the subject under 150 characters and description under 3000 characters.", "error")
            return render_template("student/new_complaint.html")

        db = get_db()
        db.execute(
            """
            INSERT INTO complaints (user_id, category, title, description, status)
            VALUES (?, ?, ?, ?, 'Pending')
            """,
            (student_id, category, title, description),
        )
        db.commit()
        flash("Your complaint has been submitted successfully. Track status below.", "success")
        return redirect(url_for("complaints_view"))

    return render_template("student/new_complaint.html")


# -----------------------------------------------------------------------------
# Admin Portal Routes
# -----------------------------------------------------------------------------

@app.route("/admin/dashboard")
@login_required
@admin_required
def admin_dashboard():
    """Administrative command center."""
    db = get_db()

    student_count = db.execute("SELECT COUNT(*) AS total FROM users WHERE role = 'student'").fetchone()["total"]
    pending_complaints_count = db.execute(
        "SELECT COUNT(*) AS total FROM complaints WHERE status = 'Pending'"
    ).fetchone()["total"]
    total_complaints_count = db.execute("SELECT COUNT(*) AS total FROM complaints").fetchone()["total"]
    notice_count = db.execute("SELECT COUNT(*) AS total FROM notices").fetchone()["total"]

    recent_complaints = db.execute(
        """
        SELECT c.id, c.category, c.title, c.status, c.created_at, u.name AS student_name
        FROM complaints c
        JOIN users u ON c.user_id = u.id
        WHERE c.status IN ('Pending', 'In Progress')
        ORDER BY c.created_at DESC
        LIMIT 4
        """
    ).fetchall()

    notices = db.execute(
        "SELECT id, title, description, created_at FROM notices ORDER BY created_at DESC LIMIT 4"
    ).fetchall()

    return render_template(
        "admin/dashboard.html",
        student_count=student_count,
        pending_complaints_count=pending_complaints_count,
        total_complaints_count=total_complaints_count,
        notice_count=notice_count,
        recent_complaints=recent_complaints,
        notices=notices,
    )


@app.route("/admin/students")
@login_required
@admin_required
def admin_students():
    """List of all enrolled students."""
    db = get_db()
    students = db.execute(
        """
        SELECT
            u.id,
            u.name,
            u.email,
            u.created_at,
            p.roll_number,
            p.department,
            p.semester,
            p.phone
        FROM users u
        LEFT JOIN student_profiles p ON u.id = p.user_id
        WHERE u.role = 'student'
        ORDER BY u.created_at DESC
        """
    ).fetchall()
    return render_template("admin/students.html", students=students)


@app.route("/admin/students/add", methods=["POST"])
@login_required
@admin_required
def admin_add_student():
    """Admin manually registers a student."""
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    roll_number = request.form.get("roll_number", "").strip().upper()
    department = request.form.get("department", "").strip()
    semester = request.form.get("semester", "Semester 3").strip()
    phone = request.form.get("phone", "").strip()
    password = request.form.get("password", "Student@123")

    if not name or not email or not roll_number:
        flash("Student name, email, and roll number are mandatory.", "error")
        return redirect(url_for("admin_students"))

    db = get_db()
    existing = db.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone()
    if existing:
        flash("Email is already taken by another account.", "error")
        return redirect(url_for("admin_students"))

    cursor = db.execute(
        """
        INSERT INTO users (name, email, password_hash, role)
        VALUES (?, ?, ?, 'student')
        """,
        (name, email, generate_password_hash(password)),
    )
    user_id = cursor.lastrowid

    db.execute(
        """
        INSERT INTO student_profiles (user_id, roll_number, department, semester, phone)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, roll_number, department, semester, phone),
    )

    # Initialize standard attendance subjects
    default_subjects = [
        ("Python Programming", 30, 25),
        ("Database Management Systems", 28, 24),
        ("Computer Networks", 28, 23),
        ("Mathematics", 24, 20),
        ("Digital Electronics", 24, 22),
        ("Soft Skills", 16, 14),
    ]
    db.executemany(
        """
        INSERT INTO attendance (student_id, subject, total_classes, attended_classes)
        VALUES (?, ?, ?, ?)
        """,
        [(user_id, subj, total, att) for subj, total, att in default_subjects],
    )
    db.commit()

    flash(f"Student '{name}' ({roll_number}) enrolled successfully!", "success")
    return redirect(url_for("admin_students"))


@app.route("/admin/students/<int:user_id>/delete", methods=["POST"])
@login_required
@admin_required
def admin_delete_student(user_id):
    """Remove student record."""
    db = get_db()
    student = db.execute("SELECT id FROM users WHERE id = ? AND role = 'student'", (user_id,)).fetchone()
    if not student:
        flash("Student record was not found.", "error")
        return redirect(url_for("admin_students"))
    # Explicit cleanup keeps this compatible with existing databases whose
    # complaint foreign key was created without ON DELETE CASCADE.
    db.execute("DELETE FROM complaints WHERE user_id = ?", (user_id,))
    db.execute("DELETE FROM assignment_submissions WHERE student_id = ?", (user_id,))
    db.execute("DELETE FROM book_loans WHERE student_id = ?", (user_id,))
    db.execute("DELETE FROM attendance WHERE student_id = ?", (user_id,))
    db.execute("DELETE FROM student_profiles WHERE user_id = ?", (user_id,))
    db.execute("DELETE FROM users WHERE id = ? AND role = 'student'", (user_id,))
    db.commit()
    flash("Student account and associated records have been removed.", "success")
    return redirect(url_for("admin_students"))


@app.route("/admin/assignments")
@login_required
@admin_required
def admin_assignments():
    """Create assignments and review/grade student submissions."""
    db = get_db()
    assignments = db.execute(
        """
        SELECT a.*, COUNT(s.id) AS submission_count
        FROM assignments a
        LEFT JOIN assignment_submissions s ON s.assignment_id = a.id
        GROUP BY a.id
        ORDER BY a.due_date ASC
        """
    ).fetchall()
    submissions = db.execute(
        """
        SELECT s.id, s.assignment_id, s.status, s.submission_text,
               s.marks_obtained, s.submitted_at, u.name AS student_name,
               u.email AS student_email, a.title AS assignment_title,
               a.max_marks
        FROM assignment_submissions s
        JOIN users u ON u.id = s.student_id
        JOIN assignments a ON a.id = s.assignment_id
        ORDER BY s.submitted_at DESC
        """
    ).fetchall()
    return render_template("admin/assignments.html", assignments=assignments, submissions=submissions)


@app.route("/admin/assignments/add", methods=["POST"])
@login_required
@admin_required
def admin_add_assignment():
    subject = request.form.get("subject", "").strip()
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    due_date = request.form.get("due_date", "").strip()
    try:
        datetime.strptime(due_date, "%Y-%m-%d")
        max_marks = int(request.form.get("max_marks", "100"))
    except (ValueError, TypeError):
        flash("Enter a valid due date and marks value.", "error")
        return redirect(url_for("admin_assignments"))
    if not subject or not title or not description or len(title) > 150 or len(description) > 3000 or not 1 <= max_marks <= 1000:
        flash("Complete all fields. Title max 150, description max 3000, marks 1–1000.", "error")
        return redirect(url_for("admin_assignments"))
    db = get_db()
    db.execute(
        "INSERT INTO assignments (subject, title, description, due_date, max_marks, created_by) VALUES (?, ?, ?, ?, ?, ?)",
        (subject, title, description, due_date, max_marks, session["user_id"]),
    )
    db.commit()
    flash("Assignment published successfully.", "success")
    return redirect(url_for("admin_assignments"))


@app.route("/admin/assignments/<int:assignment_id>/delete", methods=["POST"])
@login_required
@admin_required
def admin_delete_assignment(assignment_id):
    db = get_db()
    db.execute("DELETE FROM assignments WHERE id = ?", (assignment_id,))
    db.commit()
    flash("Assignment and its submissions have been deleted.", "success")
    return redirect(url_for("admin_assignments"))


@app.route("/admin/submissions/<int:submission_id>/grade", methods=["POST"])
@login_required
@admin_required
def admin_grade_submission(submission_id):
    db = get_db()
    submission = db.execute(
        "SELECT s.id, a.max_marks FROM assignment_submissions s JOIN assignments a ON a.id = s.assignment_id WHERE s.id = ?",
        (submission_id,),
    ).fetchone()
    if not submission:
        flash("Submission was not found.", "error")
        return redirect(url_for("admin_assignments"))
    try:
        marks = int(request.form.get("marks_obtained", ""))
    except ValueError:
        flash("Enter a valid marks value.", "error")
        return redirect(url_for("admin_assignments"))
    if not 0 <= marks <= submission["max_marks"]:
        flash(f"Marks must be between 0 and {submission['max_marks']}.", "error")
        return redirect(url_for("admin_assignments"))
    db.execute(
        "UPDATE assignment_submissions SET status = 'Graded', marks_obtained = ? WHERE id = ?",
        (marks, submission_id),
    )
    db.commit()
    flash("Submission graded successfully.", "success")
    return redirect(url_for("admin_assignments"))


@app.route("/admin/notices")
@login_required
@admin_required
def admin_notices():
    """Admin notice board manager."""
    db = get_db()
    notices = db.execute(
        "SELECT id, title, description, created_at FROM notices ORDER BY created_at DESC"
    ).fetchall()
    return render_template("admin/notices.html", notices=notices)


@app.route("/admin/notices/add", methods=["POST"])
@login_required
@admin_required
def admin_add_notice():
    """Publish a new announcement."""
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    admin_id = session["user_id"]

    if not title or not description:
        flash("Title and description cannot be empty.", "error")
        return redirect(url_for("admin_notices"))

    db = get_db()
    db.execute(
        """
        INSERT INTO notices (title, description, created_by)
        VALUES (?, ?, ?)
        """,
        (title, description, admin_id),
    )
    db.commit()
    flash("Notice published successfully!", "success")
    return redirect(url_for("admin_notices"))


@app.route("/admin/notices/<int:notice_id>/edit", methods=["POST"])
@login_required
@admin_required
def admin_edit_notice(notice_id):
    """Update existing announcement."""
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()

    if not title or not description:
        flash("Title and description cannot be empty.", "error")
        return redirect(url_for("admin_notices"))

    db = get_db()
    db.execute(
        """
        UPDATE notices
        SET title = ?, description = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (title, description, notice_id),
    )
    db.commit()
    flash("Notice updated successfully.", "success")
    return redirect(url_for("admin_notices"))


@app.route("/admin/notices/<int:notice_id>/delete", methods=["POST"])
@login_required
@admin_required
def admin_delete_notice(notice_id):
    """Delete notice from the notice board."""
    db = get_db()
    db.execute("DELETE FROM notices WHERE id = ?", (notice_id,))
    db.commit()
    flash("Notice has been deleted.", "success")
    return redirect(url_for("admin_notices"))


@app.route("/admin/complaints")
@login_required
@admin_required
def admin_complaints():
    """Admin complaints review and resolution desk."""
    db = get_db()
    status_filter = request.args.get("status", "").strip()

    total_count = db.execute("SELECT COUNT(*) AS total FROM complaints").fetchone()["total"]
    pending_count = db.execute("SELECT COUNT(*) AS total FROM complaints WHERE status = 'Pending'").fetchone()["total"]
    progress_count = db.execute("SELECT COUNT(*) AS total FROM complaints WHERE status = 'In Progress'").fetchone()["total"]
    resolved_count = db.execute("SELECT COUNT(*) AS total FROM complaints WHERE status = 'Resolved'").fetchone()["total"]

    if status_filter in ("Pending", "In Progress", "Resolved"):
        complaints = db.execute(
            """
            SELECT
                c.id,
                c.category,
                c.title,
                c.description,
                c.status,
                c.admin_remark,
                c.created_at,
                c.updated_at,
                u.name AS student_name,
                u.email AS student_email
            FROM complaints c
            JOIN users u ON c.user_id = u.id
            WHERE c.status = ?
            ORDER BY c.created_at DESC
            """,
            (status_filter,),
        ).fetchall()
    else:
        status_filter = ""
        complaints = db.execute(
            """
            SELECT
                c.id,
                c.category,
                c.title,
                c.description,
                c.status,
                c.admin_remark,
                c.created_at,
                c.updated_at,
                u.name AS student_name,
                u.email AS student_email
            FROM complaints c
            JOIN users u ON c.user_id = u.id
            ORDER BY c.created_at DESC
            """
        ).fetchall()

    return render_template(
        "admin/complaints.html",
        complaints=complaints,
        current_status=status_filter,
        total_count=total_count,
        pending_count=pending_count,
        progress_count=progress_count,
        resolved_count=resolved_count,
    )


@app.route("/admin/complaints/<int:complaint_id>/update", methods=["POST"])
@login_required
@admin_required
def admin_update_complaint(complaint_id):
    """Update complaint status and provide official resolution notes."""
    status = request.form.get("status", "Pending")
    admin_remark = request.form.get("admin_remark", "").strip()

    if status not in ("Pending", "In Progress", "Resolved"):
        flash("Invalid complaint status.", "error")
        return redirect(url_for("admin_complaints"))
    if len(admin_remark) > 1000:
        flash("Admin remarks must be 1000 characters or fewer.", "error")
        return redirect(url_for("admin_complaints"))

    db = get_db()
    exists = db.execute("SELECT id FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
    if not exists:
        flash("Complaint record was not found.", "error")
        return redirect(url_for("admin_complaints"))
    db.execute(
        """
        UPDATE complaints
        SET status = ?, admin_remark = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (status, admin_remark, complaint_id),
    )
    db.commit()
    flash(f"Complaint #CMP-{complaint_id} status updated to '{status}'.", "success")
    return redirect(url_for("admin_complaints"))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
