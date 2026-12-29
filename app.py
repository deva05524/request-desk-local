import os
from datetime import datetime, timedelta
import psycopg
from psycopg.rows import dict_row
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret")
UPLOAD_FOLDER = os.path.join("static", "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

def get_db():
    return psycopg.connect(os.getenv("DATABASE_URL"), row_factory=dict_row)

@app.route("/switch-role/<role>")
def switch_role(role):
    if role in ["employee", "receptionist", "manager"]:
        session["role"] = role
    return redirect(url_for("request_desk"))

@app.route("/", methods=["GET", "POST"])
def request_desk():
    role = session.get("role", "employee")
    current_user = "A. Sharma" if role == "employee" else ("R. Desk" if role == "receptionist" else "M. Manager")
    current_dept = "Sales"

    with get_db() as conn:
        with conn.cursor() as cur:
            # 1. Handle New Request Submission (Employee)
            if request.method == "POST" and request.form.get("form_action") == "create":
                req_type = request.form["request_type"]
                priority = request.form["priority"]
                description = request.form["description"]

                # Handle optional file upload
                file = request.files.get("attachment")
                filename = None
                if file and file.filename:
                    filename = secure_filename(file.filename)
                    file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))

                # Auto-generate Request ID & SLA Due Time
                cur.execute("SELECT COUNT(*) AS cnt FROM reception_requests")
                next_num = cur.fetchone()["cnt"] + 1
                request_code = f"REQ-2026-{next_num:04d}"
                sla_hours = 4 if priority == "Urgent" else 24
                sla_due = datetime.now() + timedelta(hours=sla_hours)

                cur.execute(
                    """
                    INSERT INTO reception_requests
                    (request_code, request_type, priority, requested_by, department,
                     description, attachment_filename, sla_due_at, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Pending')
                    """,
                    (request_code, req_type, priority, current_user, current_dept,
                     description, filename, sla_due),
                )
                flash(f"Request {request_code} submitted.", "success")
                return redirect(url_for("request_desk"))

            # 2. Handle Receptionist Actions (Accept / Return / Reject / Complete)
            if request.method == "POST" and request.form.get("form_action") == "update_status":
                req_id = request.form["req_id"]
                new_status = request.form["new_status"]
                remarks = request.form.get("remarks", "").strip()

                if new_status in ["Returned for Info", "Rejected"] and not remarks:
                    flash("Remarks are required when returning or rejecting a request.", "danger")
                    return redirect(url_for("request_desk"))

                cur.execute(
                    """
                    UPDATE reception_requests
                    SET status = %s, remarks = %s, assigned_receptionist = %s
                    WHERE id = %s
                    """,
                    (new_status, remarks, current_user, req_id),
                )
                flash(f"Request updated to {new_status}.", "info")
                return redirect(url_for("request_desk"))

            # 3. Fetch Requests (Employees see only their own; Receptionist & Manager see all)
            if role == "employee":
                cur.execute(
                    "SELECT * FROM reception_requests WHERE requested_by = %s ORDER BY submitted_at DESC",
                    (current_user,),
                )
            else:
                cur.execute("SELECT * FROM reception_requests ORDER BY submitted_at DESC")
            requests_list = cur.fetchall()

            # 4. Calculate KPI Card Counts
            pending_count = sum(1 for r in requests_list if r["status"] == "Pending")
            in_progress_count = sum(1 for r in requests_list if r["status"] in ["Accepted", "In Progress"])
            overdue_count = sum(
                1 for r in requests_list
                if r["status"] == "Pending" and r["sla_due_at"] < datetime.now()
            )

    return render_template(
        "request_desk.html",
        requests=requests_list,
        role=role,
        current_user=current_user,
        current_dept=current_dept,
        pending_count=pending_count,
        in_progress_count=in_progress_count,
        overdue_count=overdue_count,
    )

if __name__ == "__main__":
    app.run(debug=True)