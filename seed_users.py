import argparse
from getpass import getpass

from mysql.connector import IntegrityError
from werkzeug.security import generate_password_hash

from app import valid_phone
from db import get_connection

DEMO_USERS = (
    ("client", "demo_client", "Анна Учебная", "+7 (000) 000-00-01"),
    ("operator", "demo_operator", "Елена Диспетчер", None),
    ("master", "demo_master", "Иван Мастер", None),
    ("master", "demo_assistant", "Олег Мастер", None),
    ("manager", "demo_manager", "Мария Менеджер", None),
)


def create_users(users, password):
    if not 8 <= len(password) <= 128:
        raise ValueError("Пароль должен содержать от 8 до 128 символов.")
    with get_connection() as conn, conn.cursor() as cursor:
        for role, login, name, phone in users:
            if not (1 <= len(login) <= 80 and 1 <= len(name) <= 150):
                raise ValueError("Проверьте длину логина и ФИО.")
            if (role == "client" or phone) and not (phone and len(phone) <= 25 and valid_phone(phone)):
                raise ValueError("Укажите телефон из 7–15 цифр.")
            cursor.execute("SELECT id FROM roles WHERE code=%s", (role,))
            role_row = cursor.fetchone()
            if role_row is None:
                raise ValueError(f"Роль {role} отсутствует. Проверьте SQL-схему.")
            cursor.execute("""INSERT INTO users (role_id, login, full_name, phone, password_hash)
                              VALUES (%s,%s,%s,%s,%s)""",
                           (role_row[0], login, name, phone, generate_password_hash(password)))
        conn.commit()


def main():
    parser = argparse.ArgumentParser(description="Локальное создание учётных записей.")
    parser.add_argument("--demo", action="store_true", help="Создать пять учебных пользователей.")
    args = parser.parse_args()
    if args.demo:
        users = DEMO_USERS
    else:
        users = [(input("Код роли: ").strip(), input("Логин: ").strip(),
                  input("ФИО: ").strip(), input("Телефон: ").strip() or None)]
    try:
        create_users(users, getpass("Задайте локальный пароль: "))
    except IntegrityError as error:
        parser.exit(1, f"Запись не создана. Проверьте уникальность логина (MySQL {error.errno}).\n")
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    print("Созданы: " + ", ".join(user[1] for user in users))


if __name__ == "__main__":
    main()

