import os
from contextlib import contextmanager

from dotenv import load_dotenv
from flask import g
from mysql.connector import connect

load_dotenv()


def get_connection():
    return connect(
        host=os.environ.get("DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("DB_PORT", "3307")),
        user=os.environ["MYSQL_USER"],
        password=os.environ["MYSQL_PASSWORD"],
        database=os.environ.get("MYSQL_DATABASE", "repair_db"),
        charset="utf8mb4",
        connection_timeout=4,
        init_command="SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED",
    )


def connection():
    if "mysql" not in g:
        g.mysql = get_connection()
    return g.mysql


def close_connection(_error=None):
    conn = g.pop("mysql", None)
    if conn is not None:
        conn.close()


def query(sql, params=()):
    with connection().cursor(dictionary=True) as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def one(sql, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql, params=()):
    with connection().cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.lastrowid


@contextmanager
def transaction():
    conn = connection()
    try:
        yield
        conn.commit()
    except Exception:
        conn.rollback()
        raise


if __name__ == "__main__":
    with get_connection() as conn:
        print("MySQL:", conn.server_info)

