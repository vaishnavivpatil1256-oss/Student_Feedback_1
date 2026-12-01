"""Student Feedback Management System (Flask + SQLite)."""

import hmac
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, session, url_for


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "feedback.db"

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get(
    "FLASK_SECRET_KEY", "change-this-development-key-before-deployment"
)
app.config["ADMIN_PASSWORD"] = os.environ.get("ADMIN_PASSWORD", "admin123")

# Example: 2VS24CI026. The USN must start with 2VS and match this format.
USN_PATTERN = re.compile(r"^2VS\d{2}[A-Z]{2}\d{3}$")
SUBJECTS = {
    "Computer Networks": "Vidyashri B",
    "Unix System Programming": "Nilamma Sh",
    "Software Engineering and Project Management": "Pratibha Madhale",
    "Research Methodology": "Sunil Sangoli",
    "Theory of Computation": "Suchitra Powar",
    "EV": "Varsha Patil",
}
FEEDBACK_OPTIONS = {
    1: "Excellent mixing! The sound is well-balanced, clear, and professionally done.",
    2: "Good work on the mixing. The vocals and instruments blend nicely, creating a pleasant listening experience.",
    3: "The mixing needs improvement, as some instruments overpower others and the overall balance is not consistent.",
    4: "The mix sounds unclear in certain sections, with issues in volume balance and vocal clarity.",
}


@contextmanager
def get_db_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database():
    """Create the table and add new fields if an earlier app version made it."""
    with get_db_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_name TEXT NOT NULL,
                usn TEXT NOT NULL,
                subject TEXT NOT NULL,
                teacher TEXT NOT NULL,
                rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                feedback_option INTEGER NOT NULL CHECK (feedback_option BETWEEN 1 AND 4),
                feedback_number INTEGER NOT NULL DEFAULT 1,
                feedback_text TEXT NOT NULL DEFAULT '',
                comments TEXT NOT NULL,
                submitted_at TEXT NOT NULL,
                UNIQUE (usn, subject)
            )
            """
        )
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(feedback)")
        }
        additions = {
            "student_name": "TEXT NOT NULL DEFAULT ''",
            "rating": "INTEGER NOT NULL DEFAULT 3",
            "feedback_option": "INTEGER NOT NULL DEFAULT 1",
            "feedback_number": "INTEGER NOT NULL DEFAULT 1",
            "feedback_text": "TEXT NOT NULL DEFAULT ''",
            "comments": "TEXT NOT NULL DEFAULT ''",
        }
        for name, definition in additions.items():
            if name not in columns:
                connection.execute(f"ALTER TABLE feedback ADD COLUMN {name} {definition}")


initialize_database()


@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        student_name = request.form.get("student_name", "").strip()
        usn = request.form.get("usn", "").strip().upper()
        if not student_name or len(student_name) > 100:
            flash("Enter your name (up to 100 characters).", "error")
            return render_template("login.html", entered_name=student_name, entered_usn=usn)
        if not USN_PATTERN.fullmatch(usn):
            flash("Enter a valid USN beginning with 2VS (example: 2VS24CI026).", "error")
            return render_template("login.html", entered_name=student_name, entered_usn=usn)

        session.clear()
        session["student_name"] = student_name
        session["usn"] = usn
        return redirect(url_for("feedback"))

    return render_template("login.html", entered_name="", entered_usn="")


@app.route("/feedback", methods=["GET", "POST"])
def feedback():
    student_name = session.get("student_name")
    usn = session.get("usn")
    if not student_name or not usn:
        flash("Enter your name and USN to continue.", "error")
        return redirect(url_for("login"))

    def render_form():
        with get_db_connection() as connection:
            existing = connection.execute(
                "SELECT subject, rating, feedback_option FROM feedback WHERE usn = ?",
                (usn,),
            ).fetchall()
        return render_template(
            "feedback.html", student_name=student_name, usn=usn,
            subjects=SUBJECTS, options=FEEDBACK_OPTIONS, existing=existing,
        )

    if request.method == "POST":
        subject = request.form.get("subject", "")
        comments = request.form.get("comments", "").strip()
        try:
            rating = int(request.form.get("rating", ""))
            feedback_option = int(request.form.get("feedback_option", ""))
        except (TypeError, ValueError):
            rating, feedback_option = 0, 0

        if subject not in SUBJECTS:
            flash("Choose a subject from the list.", "error")
            return render_form()
        if rating not in range(1, 6):
            flash("Choose a rating from 1 to 5.", "error")
            return render_form()
        if feedback_option not in FEEDBACK_OPTIONS:
            flash("Choose one of the four feedback statements.", "error")
            return render_form()
        if not comments or len(comments) > 2000:
            flash("Enter a comment (up to 2,000 characters).", "error")
            return render_form()

        teacher = SUBJECTS[subject]  # Look up the teacher on the server.
        submitted_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with get_db_connection() as connection:
            connection.execute(
                """
                INSERT INTO feedback
                    (student_name, usn, subject, teacher, rating,
                     feedback_option, feedback_number, feedback_text,
                     comments, submitted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(usn, subject) DO UPDATE SET
                    student_name = excluded.student_name,
                    teacher = excluded.teacher,
                    rating = excluded.rating,
                    feedback_option = excluded.feedback_option,
                    feedback_number = excluded.feedback_number,
                    feedback_text = excluded.feedback_text,
                    comments = excluded.comments,
                    submitted_at = excluded.submitted_at
                """,
                (student_name, usn, subject, teacher, rating, feedback_option,
                 feedback_option, FEEDBACK_OPTIONS[feedback_option], comments, submitted_at),
            )
        return render_template(
            "thanks.html", student_name=student_name, usn=usn,
            subject=subject, teacher=teacher, rating=rating,
            feedback_text=FEEDBACK_OPTIONS[feedback_option], comments=comments,
        )

    return render_form()


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("login"))


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        password = request.form.get("password", "")
        if hmac.compare_digest(password, app.config["ADMIN_PASSWORD"]):
            session.clear()
            session["is_admin"] = True
            return redirect(url_for("admin_dashboard"))
        flash("Incorrect administrator password.", "error")
    return render_template("admin_login.html")


@app.route("/admin", methods=["GET"])
def admin_dashboard():
    if not session.get("is_admin"):
        flash("Sign in as an administrator to view feedback.", "error")
        return redirect(url_for("admin_login"))

    with get_db_connection() as connection:
        records = connection.execute(
            "SELECT * FROM feedback ORDER BY submitted_at DESC, id DESC"
        ).fetchall()
        summaries = connection.execute(
            """
            SELECT subject, teacher, COUNT(*) AS response_count,
                   ROUND(AVG(rating), 2) AS average_rating
            FROM feedback GROUP BY subject, teacher ORDER BY subject
            """
        ).fetchall()

    count = len(records)
    average_rating = round(sum(row["rating"] for row in records) / count, 2) if count else 0
    return render_template(
        "admin_dashboard.html", records=records, summaries=summaries,
        response_count=count, average_rating=average_rating,
        options=FEEDBACK_OPTIONS,
    )


@app.route("/admin/logout", methods=["POST"])
def admin_logout():
    session.clear()
    flash("Administrator signed out.", "success")
    return redirect(url_for("admin_login"))


if __name__ == "__main__":
    # Local development only. Set private environment secrets before deployment.
    app.run(debug=True)
