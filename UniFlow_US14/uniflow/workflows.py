"""Staff inbox and administrator routing configuration."""
import secrets
from functools import wraps

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from .auth import login_required_page
from .extensions import db
from .knowledge import active_forms
from .knowledge_data import CATEGORIES
from .models import Department, Request, RoutingRule, UniversityForm, User, UserRole
from .notifications import TRANSITIONS, StatusChangeError, change_status
from .submissions import STATUS_LABELS

bp = Blueprint("workflows", __name__)


def workspace_roles(*roles):
    def decorate(view):
        @wraps(view)
        @login_required_page
        def wrapped(*args, **kwargs):
            if g.user.role not in roles:
                abort(403)
            if request.method == "POST":
                token = session.get("workflow_token", "")
                if not token or token != request.form.get("token"):
                    abort(400)
            elif "workflow_token" not in session:
                session["workflow_token"] = secrets.token_urlsafe(32)
            return view(*args, **kwargs)
        return wrapped
    return decorate


@bp.get("/staff/requests")
@workspace_roles(UserRole.staff, UserRole.admin)
def inbox():
    status = request.args.get("status", "")
    department = request.args.get("department", "")
    query = db.session.query(Request, User.full_name).join(User, User.id == Request.user_id)
    if status:
        if status not in [s.value for s in STATUS_LABELS]:
            abort(400)
        query = query.filter(Request.status == status)
    if department:
        query = query.join(Request.department).filter(Department.code == department)
    page = query.options(joinedload(Request.department)).order_by(
        Request.submitted_at.desc(), Request.number.desc()).paginate(per_page=25, error_out=False)
    return render_template("inbox.html", user=g.user, active="inbox", page=page, labels=STATUS_LABELS,
                           departments=Department.query.order_by(Department.name).all(),
                           department=department, status=status)


@bp.route("/staff/requests/<uuid:req_id>", methods=["GET", "POST"])
@workspace_roles(UserRole.staff, UserRole.admin)
def incoming(req_id):
    query = Request.query.filter_by(id=req_id)
    if request.method == "POST":
        req = query.with_for_update().first_or_404()
        try:
            change_status(req, request.form.get("status"), request.form.get("note"), actor=g.user)
            db.session.commit()
        except StatusChangeError as exc:
            db.session.rollback()
            flash(str(exc))
        return redirect(url_for(".incoming", req_id=req_id))
    req = query.first_or_404()
    return render_template("incoming.html", user=g.user, active="inbox", req=req,
                           sender=db.session.get(User, req.user_id), labels=STATUS_LABELS,
                           transitions=TRANSITIONS[req.status])


@bp.get("/admin/workflows")
@workspace_roles(UserRole.admin)
def workflows():
    rules = RoutingRule.query.options(joinedload(RoutingRule.department)).order_by(
        RoutingRule.priority, RoutingRule.id).all()
    return render_template("workflows.html", user=g.user, active="workflows", rules=rules)


def validated_rule(rule, data):
    name = rule.name if rule else data.get("name", "").strip()
    if not name or len(name) > 120:
        raise ValueError("Enter a rule name of up to 120 characters.")
    try:
        priority = int(data.get("priority", ""))
        if not 0 <= priority <= 2147483647:
            raise ValueError
    except ValueError:
        raise ValueError("Enter a priority between 0 and 2147483647.") from None
    department = Department.query.filter_by(code=data.get("department")).first()
    if department is None:
        raise ValueError("Choose an existing department.")
    code = data.get("form_code") or None
    category = data.get("category") or None
    if code and not UniversityForm.query.filter_by(code=code, is_active=True).first():
        raise ValueError("Choose an active form.")
    if category and category not in CATEGORIES:
        raise ValueError("Choose an existing category.")
    keywords = [word.strip() for word in data.get("keywords", "").split(",") if word.strip()]
    if not (code or category or keywords):
        raise ValueError("Choose a form, a category, or enter a keyword.")
    return dict(name=name, department=department, priority=priority, form_code=code, category=category,
                keywords=keywords, is_active=data.get("active") == "on")


@bp.route("/admin/workflows/new", methods=["GET", "POST"])
@bp.route("/admin/workflows/<int:rule_id>", methods=["GET", "POST"])
@workspace_roles(UserRole.admin)
def edit_rule(rule_id=None):
    rule = db.get_or_404(RoutingRule, rule_id) if rule_id is not None else None
    values = rule.as_rule() if rule else dict(priority=100, active=True)
    values["keywords"] = ", ".join(values.get("keywords", []))
    message = None
    if request.method == "POST":
        values.update(request.form.to_dict())
        values["active"] = request.form.get("active") == "on"
        try:
            fields = validated_rule(rule, request.form)
            if rule is None:
                rule = RoutingRule(**fields)
                db.session.add(rule)
            else:
                for key, value in fields.items():
                    setattr(rule, key, value)
            db.session.commit()
            return redirect(url_for(".workflows"))
        except ValueError as exc:
            message = str(exc)
        except IntegrityError:
            db.session.rollback()
            message = "A rule with this name already exists."
    return render_template("workflow_edit.html", user=g.user, active="workflows", editing=rule_id is not None,
                           values=values, message=message, forms=active_forms(), categories=CATEGORIES,
                           departments=Department.query.order_by(Department.name).all()), 400 if message else 200
