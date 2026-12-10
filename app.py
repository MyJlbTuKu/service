import os
import re
import secrets
from datetime import datetime
from hmac import compare_digest

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from mysql.connector import Error, IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from db import close_connection, execute, one, query, transaction
from statistics_sql import AVERAGE_HOURS, COUNT_READY, FAULT_COUNTS

app = Flask(__name__, template_folder="frontend/templates", static_folder="frontend/static")
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=64_000,
)
app.teardown_appcontext(close_connection)

FEEDBACK_URL = (
    "https://docs.google.com/forms/d/e/"
    "1FAIpQLSdhZcExx6LSIXxk0ub55mSu-WIh23WYdGG9HY5EZhLDo7P8eA/viewform?usp=sf_link"
)
TRANSITIONS = {"new": ("in_progress",), "in_progress": ("waiting_parts", "ready"),
               "waiting_parts": ("in_progress",), "ready": ()}
PRIORITIES = {"low": "Низкий", "normal": "Обычный", "high": "Высокий"}
REQUESTS = """
SELECT r.*, m.name AS model, t.name AS equipment, s.name AS status, s.code AS state,
       f.name AS fault, c.full_name AS client, c.phone, w.full_name AS master,
       (r.due_at < NOW() AND s.code <> 'ready') AS overdue,
       TIMESTAMPDIFF(MINUTE, r.created_at, r.completed_at) AS elapsed_minutes,
       TIMESTAMPDIFF(MINUTE, r.repair_started_at, r.completed_at) AS repair_minutes
FROM requests r
JOIN equipment_models m ON m.id=r.model_id
JOIN equipment_types t ON t.id=m.type_id
JOIN statuses s ON s.id=r.status_id
JOIN fault_types f ON f.id=r.fault_type_id
JOIN users c ON c.id=r.client_id
LEFT JOIN users w ON w.id=r.master_id
"""


class InvalidInput(ValueError):
    """Invalid form value or incompatible request state."""


def render(template, **context):
    return render_template(template, priorities=PRIORITIES, **context)


@app.before_request
def identify_user():
    if request.endpoint == "static":
        return None
    if not app.secret_key:
        return "Задайте SECRET_KEY в локальном файле .env.", 503
    g.user = None
    if session.get("user_id"):
        g.user = one(
            """SELECT u.id, u.full_name, r.code AS role, r.name AS role_name
               FROM users u JOIN roles r ON r.id=u.role_id WHERE u.id=%s""",
            (session["user_id"],),
        )
    if g.user is None and request.endpoint not in {None, "login", "index"}:
        return redirect(url_for("login"))
    if request.method == "POST":
        token = session.get("csrf_token", "")
        supplied = request.form.get("csrf_token", "")
        if not token or not compare_digest(token.encode(), supplied.encode()):
            abort(400, "Обновите страницу и отправьте форму ещё раз.")
    return None


@app.context_processor
def template_context():
    def csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return session["csrf_token"]
    return {"csrf_token": csrf_token}


@app.errorhandler(InvalidInput)
def invalid_form(error):
    return render("error.html", title="Проверьте данные", message=str(error),
                  retry=request.method == "POST"), 422


@app.errorhandler(IntegrityError)
def conflict(error):
    message = ("Номер заявки, логин или назначение уже существует."
               if error.errno == 1062 else "Проверьте связанные записи и значения полей.")
    return render("error.html", title="Изменения не сохранены", message=message, retry=True), 409


@app.errorhandler(Error)
def mysql_error(error):
    app.logger.error("MySQL error %s (%s)", error.errno, error.sqlstate)
    return render("error.html", title="Ошибка базы данных",
                  message="Проверьте MySQL и настройки соединения. Затем повторите операцию."), 503


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(413)
def http_error(error):
    messages = {400: error.description, 403: "У вашей роли нет доступа к операции.",
                404: "Запись не найдена или недоступна.",
                413: "Размер отправленных данных превышает лимит."}
    return render("error.html", title=f"Ошибка {error.code}", message=messages[error.code]), error.code


def require_role(*allowed):
    if g.user["role"] not in allowed:
        abort(403)


def form_text(name, label, maximum, required=True):
    value = request.form.get(name, "").strip()
    if (required and not value) or len(value) > maximum:
        raise InvalidInput(f"Проверьте поле «{label}». Максимум {maximum} символов.")
    return value


def form_id(name, label, maximum=2_147_483_647):
    raw = request.form.get(name, "")
    if re.fullmatch(r"[0-9]{1,10}", raw) and 1 <= int(raw) <= maximum:
        return int(raw)
    raise InvalidInput(f"Выберите допустимое значение поля «{label}».")


def form_date(name):
    value = request.form.get(name, "")
    if not value:
        return None
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}", value):
            raise ValueError
        parsed = datetime.fromisoformat(value)
        if parsed.year < 1000:
            raise ValueError
        return parsed
    except ValueError as error:
        raise InvalidInput("Укажите допустимую дату и время срока.") from error


def users(role):
    return query("""SELECT u.id, u.full_name FROM users u JOIN roles r ON r.id=u.role_id
                    WHERE r.code=%s ORDER BY u.full_name, u.id""", (role,))


def require_user(user_id, role):
    user = one("""SELECT u.id FROM users u JOIN roles r ON r.id=u.role_id
                  WHERE u.id=%s AND r.code=%s""", (user_id, role))
    if user is None:
        raise InvalidInput("Выбранный пользователь не имеет нужной роли.")
    return user_id


def visibility():
    user_id = g.user["id"]
    if g.user["role"] == "client":
        return "r.client_id=%s", (user_id,)
    if g.user["role"] == "master":
        return """(r.master_id=%s OR EXISTS (
                  SELECT 1 FROM request_assistants a WHERE a.request_id=r.id AND a.master_id=%s))""", (
            user_id, user_id)
    return "1=1", ()


def load_request(request_id, lock=False):
    if lock and not one("SELECT id FROM requests WHERE id=%s FOR UPDATE", (request_id,)):
        abort(404)
    condition, params = visibility()
    row = one(REQUESTS + f" WHERE r.id=%s AND {condition}", (request_id, *params))
    if row is None:
        abort(404)
    return row


def active(row):
    if row["state"] == "ready":
        raise InvalidInput("Готовая заявка доступна только для просмотра.")


def notify(request_id, user_id, message):
    if user_id is not None:
        execute("INSERT INTO notifications (request_id, recipient_id, message) VALUES (%s,%s,%s)",
                (request_id, user_id, message))


def notify_roles(request_id, message, *roles):
    for role in roles:
        for recipient in users(role):
            notify(request_id, recipient["id"], message)


@app.get("/")
def index():
    return redirect(url_for("requests_list" if g.user else "login"))


@app.route("/login", methods=("GET", "POST"))
def login():
    if g.user:
        return redirect(url_for("requests_list"))
    if request.method == "POST":
        login_name = form_text("login", "Логин", 80)
        password = request.form.get("password", "")
        user = one("SELECT id, password_hash FROM users WHERE login=%s", (login_name,))
        if user and len(password) <= 128 and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("requests_list"))
        return render("login.html", error="Неверный логин или пароль.", login_name=login_name), 401
    return render("login.html")


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/requests")
def requests_list():
    condition, params = visibility()
    q = request.args.get("q", "").strip()[:100]
    status = request.args.get("status", "")
    overdue = g.user["role"] == "manager" and request.args.get("overdue") == "1"
    if q:
        condition += """ AND (LOCATE(%s, r.request_number)>0 OR LOCATE(%s, m.name)>0
                             OR LOCATE(%s, t.name)>0 OR LOCATE(%s, c.full_name)>0)"""
        params += (q,) * 4
    if status:
        condition += " AND s.code=%s"
        params += (status,)
    if overdue:
        condition += " AND r.due_at<NOW() AND s.code<>'ready'"
    rows = query(REQUESTS + f" WHERE {condition} ORDER BY r.created_at DESC, r.id DESC", params)
    return render("requests.html", rows=rows, q=q, status=status, overdue=overdue,
                  statuses=query("SELECT code, name FROM statuses ORDER BY id"))


@app.route("/requests/new", methods=("GET", "POST"))
def new_request():
    require_role("client", "operator")
    operator = g.user["role"] == "operator"
    if request.method == "POST":
        number = form_text("number", "Номер заявки", 40)
        description = form_text("description", "Описание", 4_000)
        model_id = form_id("model_id", "Модель")
        fault_id = form_id("fault_type_id", "Тип неисправности")
        with transaction():
            if not one("SELECT id FROM equipment_models WHERE id=%s", (model_id,)):
                raise InvalidInput("Выберите модель из справочника.")
            if not one("SELECT id FROM fault_types WHERE id=%s", (fault_id,)):
                raise InvalidInput("Выберите тип неисправности из справочника.")
            client_id = require_user(form_id("client_id", "Клиент"), "client") if operator else g.user["id"]
            due_at = form_date("due_at") if operator else None
            request_id = execute(
                """INSERT INTO requests (request_number, model_id, client_id, status_id,
                   fault_type_id, description, due_at)
                   VALUES (%s,%s,%s,(SELECT id FROM statuses WHERE code='new'),%s,%s,%s)""",
                (number, model_id, client_id, fault_id, description, due_at),
            )
        flash("Заявка зарегистрирована.")
        return redirect(url_for("detail", request_id=request_id))
    return render("new.html", models=query(
        """SELECT m.id, CONCAT(t.name, ' / ', m.name) AS name FROM equipment_models m
           JOIN equipment_types t ON t.id=m.type_id ORDER BY t.name,m.name"""),
        faults=query("SELECT id, name FROM fault_types ORDER BY id"),
        clients=users("client") if operator else [])


@app.route("/clients/new", methods=("GET", "POST"))
def new_client():
    require_role("operator")
    if request.method == "POST":
        name = form_text("name", "ФИО", 150)
        login_name = form_text("login", "Логин", 80)
        phone = form_text("phone", "Телефон", 25)
        password = request.form.get("password", "")
        if not valid_phone(phone):
            raise InvalidInput("Введите телефон из 7–15 цифр. Можно использовать +, пробелы, скобки и дефисы.")
        if not 8 <= len(password) <= 128:
            raise InvalidInput("Пароль должен содержать от 8 до 128 символов.")
        with transaction():
            execute("""INSERT INTO users (role_id, full_name, phone, login, password_hash)
                       VALUES ((SELECT id FROM roles WHERE code='client'),%s,%s,%s,%s)""",
                    (name, phone, login_name, generate_password_hash(password)))
        flash("Клиент зарегистрирован.")
        return redirect(url_for("new_request"))
    return render("client.html")


def valid_phone(phone):
    return bool(re.fullmatch(r"\+?[0-9 ()-]+", phone) and 7 <= sum(c.isdigit() for c in phone) <= 15)


@app.get("/requests/<int:request_id>")
def detail(request_id):
    row = load_request(request_id)
    manager = g.user["role"] == "manager"
    comments = query("""SELECT c.*, u.full_name AS author FROM comments c JOIN users u ON u.id=c.author_id
                        WHERE c.request_id=%s ORDER BY c.id""", (request_id,))
    assistants = query("""SELECT u.id, u.full_name FROM request_assistants a JOIN users u ON u.id=a.master_id
                          WHERE a.request_id=%s ORDER BY u.full_name""", (request_id,))
    history = query("""SELECT d.*, u.full_name AS manager FROM deadline_changes d
                       JOIN users u ON u.id=d.manager_id WHERE d.request_id=%s ORDER BY d.id DESC""",
                    (request_id,)) if manager else []
    assigned = {row["master_id"], *(a["id"] for a in assistants)}
    available = [u for u in users("master") if u["id"] not in assigned] if manager and row["state"] != "ready" else []
    return render("detail.html", row=row, comments=comments, assistants=assistants, available=available,
                  history=history, parts=query("SELECT * FROM request_parts WHERE request_id=%s ORDER BY id",
                                               (request_id,)), feedback_url=FEEDBACK_URL)


def edit_operator(row):
    request_id = row["id"]
    description = form_text("description", "Описание", 4_000)
    priority = request.form.get("priority")
    if priority not in PRIORITIES:
        raise InvalidInput("Выберите приоритет из списка.")
    master_id = row["master_id"]
    if row["state"] == "new":
        master_id = (require_user(form_id("master_id", "Мастер"), "master")
                     if request.form.get("master_id") else None)
        if master_id and one("SELECT master_id FROM request_assistants WHERE request_id=%s AND master_id=%s",
                             (request_id, master_id)):
            raise InvalidInput("Выберите мастера, который ещё не назначен помощником.")
    due_at = row["due_at"] or form_date("due_at")
    execute("""UPDATE requests SET description=%s, priority=%s, master_id=%s, due_at=%s
               WHERE id=%s""", (description, priority, master_id, due_at, request_id))
    if master_id != row["master_id"]:
        notify(request_id, master_id, f"Вам назначена заявка № {row['request_number']}.")
    row["master_id"] = master_id


def change_status(row):
    next_state = request.form.get("state", row["state"])
    role = g.user["role"]
    if next_state == row["state"]:
        if role == "master":
            raise InvalidInput("Выберите следующий этап ремонта.")
        return
    if next_state not in TRANSITIONS[row["state"]] or (role == "operator" and next_state == "ready"):
        raise InvalidInput("Такой переход статуса недоступен.")
    if not row["master_id"]:
        raise InvalidInput("Сначала назначьте основного мастера.")
    report = form_text("work_report", "Отчёт о работах", 4_000) if next_state == "ready" else None
    status = one("SELECT id, name FROM statuses WHERE code=%s", (next_state,))
    execute("""UPDATE requests SET status_id=%s,
               repair_started_at=IF(%s='in_progress',COALESCE(repair_started_at,NOW()),repair_started_at),
               completed_at=IF(%s='ready',NOW(),completed_at), work_report=%s
               WHERE id=%s""", (status["id"], next_state, next_state, report, row["id"]))
    message = f"Заявка № {row['request_number']} · {status['name']}."
    notify(row["id"], row["client_id"], message)
    if next_state == "ready":
        notify_roles(row["id"], message, "operator", "manager")


@app.route("/requests/<int:request_id>/edit", methods=("GET", "POST"))
def edit_request(request_id):
    require_role("client", "operator", "master")
    if request.method == "POST":
        with transaction():
            row = load_request(request_id, lock=True)
            active(row)
            role = g.user["role"]
            if role == "client":
                execute("UPDATE requests SET description=%s WHERE id=%s",
                        (form_text("description", "Описание", 4_000), request_id))
            else:
                if role == "operator":
                    edit_operator(row)
                elif row["master_id"] != g.user["id"]:
                    abort(403)
                change_status(row)
        flash("Изменения сохранены.")
        return redirect(url_for("detail", request_id=request_id))
    row = load_request(request_id)
    active(row)
    role = g.user["role"]
    if role == "master" and row["master_id"] != g.user["id"]:
        abort(403)
    permitted = TRANSITIONS[row["state"]]
    statuses = [s for s in query("SELECT code, name FROM statuses ORDER BY id")
                if s["code"] in permitted and (role != "operator" or s["code"] != "ready")]
    return render("edit.html", row=row, statuses=statuses,
                  masters=users("master") if role == "operator" and row["state"] == "new" else [])


@app.post("/requests/<int:request_id>/comments")
def add_comment(request_id):
    require_role("master")
    body = form_text("body", "Комментарий", 2_000)
    help_requested = request.form.get("help") == "1"
    with transaction():
        row = load_request(request_id, lock=True)
        active(row)
        if help_requested:
            body = "Требуется помощь: " + body
            notify_roles(request_id, f"Требуется помощь по заявке № {row['request_number']}.", "manager")
        execute("INSERT INTO comments (request_id, author_id, body) VALUES (%s,%s,%s)",
                (request_id, g.user["id"], body))
    flash("Комментарий добавлен.")
    return redirect(url_for("detail", request_id=request_id))


@app.post("/requests/<int:request_id>/parts")
def add_part(request_id):
    require_role("master")
    name = form_text("name", "Запчасть", 150)
    quantity = form_id("quantity", "Количество", 10_000)
    with transaction():
        active(load_request(request_id, lock=True))
        execute("INSERT INTO request_parts (request_id, name, quantity) VALUES (%s,%s,%s)",
                (request_id, name, quantity))
    flash("Запчасть добавлена.")
    return redirect(url_for("detail", request_id=request_id))


@app.post("/requests/<int:request_id>/assist")
def assign_assistant(request_id):
    require_role("manager")
    with transaction():
        row = load_request(request_id, lock=True)
        active(row)
        master_id = require_user(form_id("master_id", "Мастер"), "master")
        if master_id == row["master_id"]:
            raise InvalidInput("Основной мастер уже назначен на заявку.")
        execute("INSERT INTO request_assistants (request_id, master_id, assigned_by) VALUES (%s,%s,%s)",
                (request_id, master_id, g.user["id"]))
        notify(request_id, master_id, f"Вы привлечены к заявке № {row['request_number']}.")
    flash("Дополнительный мастер назначен.")
    return redirect(url_for("detail", request_id=request_id))


@app.post("/requests/<int:request_id>/extend")
def extend_deadline(request_id):
    require_role("manager")
    new_due = form_date("due_at")
    agreement = form_text("agreement", "Подтверждение согласования", 1_000)
    try:
        agreed_on = datetime.strptime(request.form.get("agreed_on", ""), "%Y-%m-%d").date()
    except ValueError as error:
        raise InvalidInput("Укажите дату согласования с клиентом.") from error
    if request.form.get("confirmed") != "1":
        raise InvalidInput("Подтвердите согласие клиента.")
    with transaction():
        row = load_request(request_id, lock=True)
        active(row)
        if not row["due_at"] or not new_due or new_due <= row["due_at"]:
            raise InvalidInput("Новый срок должен быть позже текущего согласованного срока.")
        if not row["created_at"].date() <= agreed_on <= one("SELECT CURRENT_DATE AS today")["today"]:
            raise InvalidInput("Дата согласования должна быть между регистрацией заявки и сегодняшним днём.")
        execute("""INSERT INTO deadline_changes (request_id,manager_id,old_due_at,new_due_at,agreement_note)
                   VALUES (%s,%s,%s,%s,%s)""",
                (request_id, g.user["id"], row["due_at"], new_due, f"{agreed_on:%d.%m.%Y} — {agreement}"))
        execute("UPDATE requests SET due_at=%s WHERE id=%s", (new_due, request_id))
        message = f"Новый срок заявки № {row['request_number']} · {new_due:%d.%m.%Y %H:%M}."
        notify(request_id, row["client_id"], message)
        notify(request_id, row["master_id"], message)
    flash("Срок продлён. Согласование записано в историю.")
    return redirect(url_for("detail", request_id=request_id))


@app.get("/notifications")
def notifications():
    return render("notifications.html", rows=query(
        """SELECT n.*, r.request_number FROM notifications n JOIN requests r ON r.id=n.request_id
           WHERE n.recipient_id=%s ORDER BY n.is_read, n.id DESC""", (g.user["id"],)))


@app.post("/notifications/<int:notification_id>/read")
def read_notification(notification_id):
    with transaction():
        params = (notification_id, g.user["id"])
        if not one("SELECT id FROM notifications WHERE id=%s AND recipient_id=%s", params):
            abort(404)
        execute("UPDATE notifications SET is_read=TRUE WHERE id=%s AND recipient_id=%s", params)
    return redirect(url_for("notifications"))


@app.get("/reports")
def reports():
    require_role("operator", "manager")
    return render("reports.html", completed=one(COUNT_READY)["completed_count"],
                  average=one(AVERAGE_HOURS)["avg_hours"], faults=query(FAULT_COUNTS))

