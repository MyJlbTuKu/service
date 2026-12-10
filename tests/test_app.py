import os
import uuid
from datetime import datetime, timedelta

import pytest

from app import app, valid_phone
from db import get_connection
from seed_users import create_users


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setitem(app.config, "SECRET_KEY", "test-session-key")
    monkeypatch.setitem(app.config, "TESTING", True)


def submit(client, path, **data):
    with client.session_transaction() as session:
        data["csrf_token"] = session.get("csrf_token")
    return client.post(path, data=data)


def test_guest_redirects_to_login():
    with app.test_client() as client:
        response = client.get("/requests")
        assert response.status_code == 302
        assert response.location == "/login"


def test_invalid_csrf_is_rejected():
    with app.test_client() as client:
        assert client.get("/login").status_code == 200
        assert client.post("/login", data={"login": "demo", "password": "irrelevant"}).status_code == 400


@pytest.mark.parametrize(("phone", "expected"), [
    ("+7 (000) 000-00-01", True), ("1234567", True), ("123456", False),
    ("++++1234567", False), ("1234567890123456", False),
])
def test_phone_boundaries(phone, expected):
    assert valid_phone(phone) == expected


@pytest.mark.skipif(os.environ.get("REPAIR_INTEGRATION") != "1", reason="requires separate repair_test database")
def test_workflow():
    assert os.environ.get("MYSQL_DATABASE") == "repair_test"
    suffix = uuid.uuid4().hex[:8]
    password = uuid.uuid4().hex
    accounts = {
        label: (role, f"test_{label}_{suffix}", f"Тест {label}", "+7 (000) 000-00-01")
        for label, role in (("client", "client"), ("other", "client"), ("operator", "operator"),
                            ("master", "master"), ("assistant", "master"), ("manager", "manager"))
    }
    create_users(accounts.values(), password)
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT id, login FROM users")
        ids = {login: user_id for user_id, login in cursor.fetchall()}
        cursor.execute("SELECT MIN(id) FROM equipment_models")
        model_id = cursor.fetchone()[0]
        cursor.execute("SELECT MIN(id) FROM fault_types")
        fault_id = cursor.fetchone()[0]

    clients = {}
    for label, account in accounts.items():
        client = app.test_client()
        assert client.get("/login").status_code == 200
        assert submit(client, "/login", login=account[1], password="wrong").status_code == 401
        assert submit(client, "/login", login=account[1], password=password).status_code == 302
        clients[label] = client
        assert client.get("/requests").status_code == 200

    operator, master, assistant, manager, owner, other = (
        clients[k] for k in ("operator", "master", "assistant", "manager", "client", "other"))
    user_id = lambda label: ids[accounts[label][1]]
    assert operator.get("/clients/new").status_code == 200
    assert submit(operator, "/clients/new", login=f"registered_{suffix}", name="Учебный клиент",
                  phone="+7 (000) 000-00-02", password=password).status_code == 302
    assert manager.get("/reports").status_code == 200
    assert owner.get("/reports").status_code == 403
    assert operator.get("/requests/new").status_code == 200
    almost_yesterday = (datetime.now() - timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M")
    number = "TEST-" + suffix
    create = dict(number=number, model_id=model_id, fault_type_id=fault_id, client_id=user_id("client"),
                  description="Учебная заявка", due_at=almost_yesterday)
    response = submit(operator, "/requests/new", **create)
    assert response.status_code == 302
    path = response.location
    assert submit(operator, "/requests/new", **create).status_code == 409
    assert number.encode() in owner.get(f"/requests?q={number}").data
    assert number.encode() not in owner.get("/requests?q=NONE-FOUND").data
    assert number.encode() in manager.get("/requests?overdue=1").data
    assert other.get(path).status_code == 404
    assert other.get(path + "/edit").status_code == 404
    assert submit(owner, path + "/edit", description="Уточнение клиента").status_code == 302
    assert submit(owner, path + "/extend").status_code == 403

    assert operator.get(path + "/edit").status_code == 200
    edit = dict(description="Учебная заявка", priority="high", state="in_progress")
    assert submit(operator, path + "/edit", master_id=user_id("client"), **edit).status_code == 422
    assert submit(operator, path + "/edit", master_id=user_id("master"), **edit).status_code == 302
    assert master.get(path).status_code == 200
    assert assistant.get(path).status_code == 404
    assert submit(master, path + "/comments", body="Нужна консультация", help="1").status_code == 302
    assert number.encode() in manager.get("/notifications").data
    assert submit(manager, path + "/assist", master_id=user_id("master")).status_code == 422
    assert submit(manager, path + "/assist", master_id=user_id("assistant")).status_code == 302
    assert submit(manager, path + "/assist", master_id=user_id("assistant")).status_code == 409
    assert assistant.get(path).status_code == 200
    assert submit(assistant, path + "/edit", state="ready", work_report="Тест").status_code == 403
    assert submit(assistant, path + "/parts", name="Плата", quantity=0).status_code == 422
    assert submit(assistant, path + "/parts", name="Плата", quantity=1).status_code == 302

    deadline = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    extend = dict(due_at=deadline, agreed_on=datetime.now().date().isoformat(),
                  agreement="Согласовано по телефону")
    assert submit(manager, path + "/extend", **extend).status_code == 422
    assert submit(manager, path + "/extend", confirmed="1", **extend).status_code == 302
    assert number.encode() not in manager.get("/requests?overdue=1").data
    assert "Согласовано по телефону".encode() in manager.get(path).data
    assert submit(master, path + "/edit", state="waiting_parts").status_code == 302
    assert submit(master, path + "/edit", state="ready", work_report="Готово").status_code == 422
    assert submit(master, path + "/edit", state="in_progress").status_code == 302
    assert submit(master, path + "/edit", state="ready", work_report="").status_code == 422
    assert submit(master, path + "/edit", state="ready", work_report="Плата заменена").status_code == 302
    assert b"feedback_qr.png" in owner.get(path).data
    assert owner.get("/static/feedback_qr.png").status_code == 200
    assert submit(owner, path + "/edit", description="Изменение после сдачи").status_code == 422
    assert "Плата заменена".encode() in owner.get(path).data

    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("""SELECT id FROM notifications WHERE recipient_id=%s AND request_id=%s
                          ORDER BY id DESC LIMIT 1""", (user_id("client"), int(path.rsplit("/", 1)[-1])))
        notice_id = cursor.fetchone()[0]
    assert submit(other, f"/notifications/{notice_id}/read").status_code == 404
    assert submit(owner, f"/notifications/{notice_id}/read").status_code == 302
    assert "Прочитано".encode() in owner.get("/notifications").data
    assert operator.get("/reports").status_code == 200
    assert submit(owner, "/logout").status_code == 302
    assert owner.get(path).location == "/login"

