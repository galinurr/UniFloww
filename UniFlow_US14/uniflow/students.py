"""Administrator tools for student accounts and their UniFlow records."""
from functools import wraps
import re

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload
from werkzeug.security import generate_password_hash

from .auth import is_university_email
from .extensions import db
from .models import Document, Request, User, UserRole
from .verification import now_utc
from .workflows import workspace_roles

bp = Blueprint("students", __name__)
admin_only = workspace_roles(UserRole.admin)


def get_student(student_id):
    student = db.get_or_404(User, student_id)
    if student.role != UserRole.student:
        abort(404)
    return student


@bp.get("/admin/students")
@admin_only
def student_list():
    document_counts = (db.session.query(Document.user_id.label("user_id"),
                                         func.count(Document.id).label("document_count"))
                       .group_by(Document.user_id).subquery())
    request_counts = (db.session.query(Request.user_id.label("user_id"),
                                        func.count(Request.id).label("request_count"))
                      .group_by(Request.user_id).subquery())
    query = (db.session.query(
        User, func.coalesce(document_counts.c.document_count, 0),
        func.coalesce(request_counts.c.request_count, 0))
        .outerjoin(document_counts, document_counts.c.user_id == User.id)
        .outerjoin(request_counts, request_counts.c.user_id == User.id)
        .filter(User.role == UserRole.student))
    search = (request.args.get("q") or "").strip()
    if search:
        term = f"%{search}%"
        query = query.filter(or_(User.full_name.ilike(term), User.email.ilike(term)))
    page = query.order_by(User.full_name, User.email).paginate(per_page=25, error_out=False)
    total_students = User.query.filter_by(role=UserRole.student).count()
    return render_template("students.html", user=g.user, active="students", page=page,
                           total_students=total_students, search=search)


@bp.route("/admin/students/new", methods=["GET", "POST"])
@admin_only
def add_student():
    values = {"full_name": "", "email": ""}
    if request.method == "POST":
        values = {"full_name": (request.form.get("full_name") or "").strip(),
                  "email": (request.form.get("email") or "").strip().lower()}
        password = request.form.get("password") or ""
        if not values["full_name"] or len(values["full_name"]) > 120:
            flash("Enter a student name of up to 120 characters.")
        elif not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", values["email"]):
            flash("Enter a valid student email address.")
        elif not is_university_email(values["email"]):
            flash("Student email must use the university email domain.")
        elif len(password) < 8 or len(password) > 256:
            flash("Set an initial password between 8 and 256 characters.")
        elif User.query.filter_by(email=values["email"]).first():
            flash("An account with this email already exists.")
        else:
            now = now_utc()
            student = User(full_name=values["full_name"], email=values["email"],
                           password_hash=generate_password_hash(password), role=UserRole.student,
                           email_verified_at=now, onboarded_at=now)
            db.session.add(student)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash("An account with this email already exists.")
            else:
                flash("Student account created. Share the initial password with the student securely.")
                return redirect(url_for(".student_detail", student_id=student.id))
    return render_template("student_new.html", user=g.user, active="students", values=values)


@bp.get("/admin/students/<uuid:student_id>")
@admin_only
def student_detail(student_id):
    student = get_student(student_id)
    documents = (Document.query.filter_by(user_id=student.id)
                 .options(joinedload(Document.classification))
                 .order_by(Document.uploaded_at.desc()).all())
    requests = (Request.query.filter_by(user_id=student.id)
                .options(joinedload(Request.department), joinedload(Request.attachments),
                         joinedload(Request.history))
                .order_by(Request.submitted_at.desc(), Request.number.desc()).all())
    return render_template("student_detail.html", user=g.user, active="students", student=student,
                           documents=documents, requests=requests)


@bp.post("/admin/students/<uuid:student_id>/delete")
@admin_only
def delete_student(student_id):
    student = get_student(student_id)
    confirmation = (request.form.get("confirm_email") or "").strip().lower()
    if confirmation != student.email:
        flash("The email confirmation did not match. The student account was not deleted.")
        return redirect(url_for(".student_detail", student_id=student.id))
    email = student.email
    db.session.delete(student)
    db.session.commit()
    flash(f"Student account {email} and its associated records were deleted.")
    return redirect(url_for(".student_list"))
