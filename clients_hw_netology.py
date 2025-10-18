from __future__ import annotations

import re
from typing import Iterable, List, Optional, Dict, Any

import psycopg2
from psycopg2.extensions import connection as _PGConnection
from psycopg2.extras import RealDictCursor


DB_NAME = "clients_db"
DB_USER = "postgres"
DB_PASSWORD = "postgres"
DB_HOST = "localhost"
DB_PORT = 5432


def normalize_phone(phone: str) -> str:
    if phone is None:
        raise ValueError("phone is None")
    digits = re.sub(r"\D+", "", phone)
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    return digits


def execute(conn: _PGConnection, sql: str, params: Optional[Iterable[Any]] = None) -> None:
    with conn.cursor() as cur:
        cur.execute(sql, params)
    conn.commit()


def fetchall(conn: _PGConnection, sql: str, params: Optional[Iterable[Any]] = None) -> List[Dict[str, Any]]:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    return [dict(r) for r in rows]


def fetchone(conn: _PGConnection, sql: str, params: Optional[Iterable[Any]] = None) -> Optional[Dict[str, Any]]:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return dict(row) if row else None

def create_db(conn: _PGConnection) -> None:

    execute(
        conn,
        """
        CREATE TABLE IF NOT EXISTS clients (
            id SERIAL PRIMARY KEY,
            first_name VARCHAR(100) NOT NULL,
            last_name  VARCHAR(100) NOT NULL,
            email      VARCHAR(255) UNIQUE NOT NULL
        );
        """
    )
    execute(
        conn,
        """
        CREATE TABLE IF NOT EXISTS phones (
            id SERIAL PRIMARY KEY,
            client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
            phone VARCHAR(32) UNIQUE
        );
        """
    )

def add_client(conn: _PGConnection,
               first_name: str,
               last_name: str,
               email: str,
               phones: Optional[Iterable[str]] = None) -> int:

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO clients(first_name, last_name, email)
            VALUES (%s, %s, %s)
            RETURNING id;
            """,
            (first_name, last_name, email),
        )
        client_id = cur.fetchone()[0]

    conn.commit()

    # телефоны
    if phones:
        for p in phones:
            add_phone(conn, client_id, p)

    return client_id


def add_phone(conn: _PGConnection, client_id: int, phone: str) -> None:
    norm = normalize_phone(phone)
    execute(
        conn,
        "INSERT INTO phones(client_id, phone) VALUES (%s, %s);",
        (client_id, norm),
    )

def change_client(conn: _PGConnection,
                  client_id: int,
                  first_name: Optional[str] = None,
                  last_name: Optional[str] = None,
                  email: Optional[str] = None,
                  phones: Optional[Iterable[str]] = None) -> None:

    fields = []
    params: List[Any] = []
    if first_name is not None:
        fields.append("first_name = %s")
        params.append(first_name)
    if last_name is not None:
        fields.append("last_name = %s")
        params.append(last_name)
    if email is not None:
        fields.append("email = %s")
        params.append(email)

    if fields:
        params.append(client_id)
        execute(conn, f"UPDATE clients SET {', '.join(fields)} WHERE id = %s;", params)

    if phones is not None:
        # Полная замена списка телефонов
        execute(conn, "DELETE FROM phones WHERE client_id = %s;", (client_id,))
        for p in phones:
            add_phone(conn, client_id, p)


def delete_phone(conn: _PGConnection, client_id: int, phone: str) -> int:
    norm = normalize_phone(phone)
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM phones WHERE client_id = %s AND phone = %s;",
            (client_id, norm),
        )
        deleted = cur.rowcount
    conn.commit()
    return deleted


def delete_client(conn: _PGConnection, client_id: int) -> int:
    with conn.cursor() as cur:
        cur.execute("DELETE FROM clients WHERE id = %s;", (client_id,))
        deleted = cur.rowcount
    conn.commit()
    return deleted


def find_client(conn: _PGConnection,
                first_name: Optional[str] = None,
                last_name: Optional[str] = None,
                email: Optional[str] = None,
                phone: Optional[str] = None) -> List[Dict[str, Any]]:

    conditions = []
    params: List[Any] = []

    if first_name is not None:
        conditions.append("c.first_name ILIKE %s")
        params.append(first_name)
    if last_name is not None:
        conditions.append("c.last_name ILIKE %s")
        params.append(last_name)
    if email is not None:
        conditions.append("c.email ILIKE %s")
        params.append(email)
    if phone is not None:
        conditions.append("p.phone = %s")
        params.append(normalize_phone(phone))

    where_sql = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    sql = f"""
        SELECT
            c.id,
            c.first_name,
            c.last_name,
            c.email,
            COALESCE(array_agg(p.phone ORDER BY p.phone) FILTER (WHERE p.phone IS NOT NULL), '{{}}') AS phones
        FROM clients c
        LEFT JOIN phones p ON p.client_id = c.id
        {where_sql}
        GROUP BY c.id, c.first_name, c.last_name, c.email
        ORDER BY c.id;
    """
    return fetchall(conn, sql, params)


def _get_connection() -> _PGConnection:
    """Создать подключение с текущим DSN."""
    return psycopg2.connect(
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
    )


def demo() -> None:

    conn = _get_connection()
    try:
        print("== Создаём структуру БД ==")
        create_db(conn)

        print("\n== Добавляем клиентов ==")
        ivan_id = add_client(conn, "Иван", "Иванов", "ivan@example.com", ["+7 (999) 111-22-33"])
        petr_id = add_client(conn, "Пётр", "Петров", "petr@example.com")

        print("Иван id:", ivan_id, "Пётр id:", petr_id)

        print("\n== Добавляем телефоны ==")
        add_phone(conn, petr_id, "8 (800) 555-35-35")
        add_phone(conn, petr_id, "+7 495 123-45-67")

        print("\n== Меняем данные клиента ==")
        change_client(conn, ivan_id, email="ivan.new@example.com", phones=["+7 921 000-00-01", "89210000002"])

        print("\n== Поиск клиента по email ==")
        rows = find_client(conn, email="%@example.com")
        for r in rows:
            print(r)

        print("\n== Поиск клиента по телефону ==")
        rows = find_client(conn, phone="+7 (921) 000-00-02")
        for r in rows:
            print(r)

        print("\n== Удаляем один телефон ==")
        deleted = delete_phone(conn, petr_id, "8 (800) 555-35-35")
        print("Удалено телефонов:", deleted)

        print("\n== Итоговый список клиентов ==")
        for r in find_client(conn):
            print(r)

        print("\n== Удаляем клиента ==")
        deleted = delete_client(conn, ivan_id)
        print("Удалено клиентов:", deleted)

        print("\n== После удаления ==")
        for r in find_client(conn):
            print(r)

    finally:
        conn.close()


if __name__ == "__main__":
    demo()
