"""Локальная первичная настройка AI Quiz для существующей PostgreSQL."""

import json
import os
from pathlib import Path
import secrets
import tkinter as tk
from tkinter import messagebox, ttk

import psycopg
from psycopg import sql


CONFIG = Path(os.environ["LOCALAPPDATA"]) / "AIQuiz" / "postgres.json"


def provision(password):
    if CONFIG.exists():
        raise ValueError("Настройки AI Quiz уже существуют. Ничего не изменено.")
    params = dict(host="127.0.0.1", port=5432, connect_timeout=6)
    role = "ai_quiz_app"
    databases = ("ai_quiz", "test_ai_quiz")
    config = {
        "USER": role,
        "PASSWORD": secrets.token_urlsafe(36),
        "SECRET_KEY": secrets.token_urlsafe(56),
    }
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(
        **params, dbname="postgres", user="postgres", password=password, autocommit=True
    ) as conn:
        if conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
            raise ValueError("Роль ai_quiz_app уже существует. Её пароль не менялся.")
        if conn.execute("SELECT 1 FROM pg_database WHERE datname IN (%s,%s)", databases).fetchone():
            raise ValueError("Имя базы AI Quiz уже занято. Существующие базы не менялись.")
        with CONFIG.open("x", encoding="utf8") as file:
            json.dump(config, file)
        try:
            conn.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE"
                ).format(sql.Identifier(role), sql.Literal(config["PASSWORD"]))
            )
        except psycopg.Error:
            CONFIG.unlink()
            raise
        for name in databases:
            conn.execute(
                sql.SQL("CREATE DATABASE {} OWNER {} ENCODING 'UTF8' TEMPLATE template0").format(
                    sql.Identifier(name), sql.Identifier(role)
                )
            )
            conn.execute(
                sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name))
            )
    with psycopg.connect(
        **params, dbname=databases[0], user=role, password=config["PASSWORD"]
    ) as conn:
        conn.execute("SELECT 1")


def main():
    root = tk.Tk()
    root.title("AI Quiz — настройка PostgreSQL")
    frame = ttk.Frame(root, padding=22)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="PostgreSQL 18  ·  127.0.0.1:5432", font=("Segoe UI", 13, "bold")).pack(
        anchor="w"
    )
    ttk.Label(
        frame,
        text="Будут созданы базы ai_quiz и test_ai_quiz и роль ai_quiz_app.\n"
        "Пароль администратора не сохраняется.",
        padding=(0, 12),
    ).pack(anchor="w")
    ttk.Label(frame, text="Пароль пользователя postgres").pack(anchor="w")
    field = ttk.Entry(frame, show="•", width=48)
    field.pack(fill="x", pady=8)
    field.focus_set()

    def submit(event=None):
        password = field.get()
        field.delete(0, "end")
        try:
            if not password:
                raise ValueError("Введите пароль.")
            provision(password)
        except ValueError as exc:
            messagebox.showerror("Настройка", str(exc))
        except psycopg.OperationalError:
            messagebox.showerror(
                "Подключение", "Проверьте пароль postgres и доступность сервера на порту 5432."
            )
        except (psycopg.Error, OSError) as exc:
            messagebox.showerror(
                "Настройка", f"Ошибка {type(exc).__name__}. Код {getattr(exc, 'sqlstate', None)}"
            )
        else:
            print("AI Quiz PostgreSQL ready", flush=True)
            root.destroy()

    ttk.Button(frame, text="Создать базы и подключить AI Quiz", command=submit).pack(
        anchor="e", pady=6
    )
    root.bind("<Return>", submit)
    root.mainloop()


if __name__ == "__main__":
    main()
