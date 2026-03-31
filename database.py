"""
Banco de dados SQLite para armazenamento multi-usuário.
Cada usuário do Telegram tem suas próprias configurações e alertas.
"""

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import config


def get_connection():
    """Cria conexão com o banco de dados."""
    db_path = Path(config.DATABASE_PATH)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    """Cria as tabelas se não existirem."""
    conn = get_connection()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                chat_id INTEGER PRIMARY KEY,
                username TEXT DEFAULT '',
                first_name TEXT DEFAULT '',
                entry_price REAL DEFAULT 0.0,
                btc_amount REAL DEFAULT 0.0,
                currency TEXT DEFAULT 'brl',
                purchase_brl REAL DEFAULT 0.0,
                purchase_date TEXT DEFAULT '',
                notifications_enabled INTEGER DEFAULT 1,
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                percent REAL NOT NULL,
                type TEXT NOT NULL DEFAULT 'sell',
                active INTEGER DEFAULT 1,
                notified INTEGER DEFAULT 0,
                FOREIGN KEY (chat_id) REFERENCES users(chat_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                price REAL NOT NULL,
                currency TEXT DEFAULT 'brl'
            );

            CREATE INDEX IF NOT EXISTS idx_alerts_chat_id ON alerts(chat_id);
            CREATE INDEX IF NOT EXISTS idx_history_timestamp ON price_history(timestamp);
        """)
        conn.commit()
    finally:
        conn.close()


# ==================== USERS ====================

def get_or_create_user(chat_id, username="", first_name=""):
    """Registra um novo usuário ou retorna o existente."""
    conn = get_connection()
    try:
        user = conn.execute("SELECT * FROM users WHERE chat_id = ?", (chat_id,)).fetchone()
        if user:
            # Atualizar username/nome caso tenha mudado
            conn.execute(
                "UPDATE users SET username = ?, first_name = ? WHERE chat_id = ?",
                (username, first_name, chat_id)
            )
            conn.commit()
            return dict(conn.execute("SELECT * FROM users WHERE chat_id = ?", (chat_id,)).fetchone())

        conn.execute(
            "INSERT INTO users (chat_id, username, first_name) VALUES (?, ?, ?)",
            (chat_id, username, first_name)
        )
        conn.commit()

        # Criar alertas padrão
        default_alerts = [
            ("Lucro 5%", 5.0, "sell"),
            ("Lucro 10%", 10.0, "sell"),
            ("Lucro 20%", 20.0, "sell"),
            ("Queda -5%", -5.0, "buy"),
            ("Queda -10%", -10.0, "buy"),
        ]
        for name, pct, atype in default_alerts:
            conn.execute(
                "INSERT INTO alerts (chat_id, name, percent, type) VALUES (?, ?, ?, ?)",
                (chat_id, name, pct, atype)
            )
        conn.commit()

        return dict(conn.execute("SELECT * FROM users WHERE chat_id = ?", (chat_id,)).fetchone())
    finally:
        conn.close()


def get_user(chat_id):
    """Retorna dados do usuário."""
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM users WHERE chat_id = ?", (chat_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def update_user(chat_id, **kwargs):
    """Atualiza campos do usuário."""
    allowed = {"entry_price", "btc_amount", "currency", "notifications_enabled", "purchase_brl", "purchase_date"}
    fields = {k: v for k, v in kwargs.items() if k in allowed}
    if not fields:
        return

    conn = get_connection()
    try:
        sets = ", ".join(f"{k} = ?" for k in fields)
        values = list(fields.values()) + [chat_id]
        conn.execute(f"UPDATE users SET {sets} WHERE chat_id = ?", values)
        conn.commit()
    finally:
        conn.close()


def get_all_users_with_notifications():
    """Retorna todos os usuários com notificações ativadas."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM users WHERE notifications_enabled = 1 AND entry_price > 0"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_total_users():
    """Retorna total de usuários registrados."""
    conn = get_connection()
    try:
        row = conn.execute("SELECT COUNT(*) as total FROM users").fetchone()
        return row["total"]
    finally:
        conn.close()


# ==================== ALERTS ====================

def get_alerts(chat_id):
    """Retorna alertas do usuário."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM alerts WHERE chat_id = ? ORDER BY percent ASC",
            (chat_id,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def add_alert(chat_id, name, percent, alert_type=None):
    """Adiciona um novo alerta."""
    if alert_type is None:
        alert_type = "sell" if percent > 0 else "buy"

    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO alerts (chat_id, name, percent, type) VALUES (?, ?, ?, ?)",
            (chat_id, name, percent, alert_type)
        )
        conn.commit()
    finally:
        conn.close()


def delete_alert(alert_id, chat_id):
    """Remove um alerta (com verificação de ownership)."""
    conn = get_connection()
    try:
        conn.execute(
            "DELETE FROM alerts WHERE id = ? AND chat_id = ?",
            (alert_id, chat_id)
        )
        conn.commit()
    finally:
        conn.close()


def reset_alerts(chat_id):
    """Reseta o status 'notified' de todos os alertas do usuário."""
    conn = get_connection()
    try:
        conn.execute(
            "UPDATE alerts SET notified = 0 WHERE chat_id = ?",
            (chat_id,)
        )
        conn.commit()
    finally:
        conn.close()


def mark_alert_notified(alert_id):
    """Marca um alerta como notificado."""
    conn = get_connection()
    try:
        conn.execute("UPDATE alerts SET notified = 1 WHERE id = ?", (alert_id,))
        conn.commit()
    finally:
        conn.close()


def get_pending_alerts_for_user(chat_id):
    """Retorna alertas ativos e ainda não notificados."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM alerts WHERE chat_id = ? AND active = 1 AND notified = 0",
            (chat_id,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ==================== PRICE HISTORY ====================

def add_price_point(price, currency="brl"):
    """Adiciona um ponto ao histórico de preços."""
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO price_history (timestamp, price, currency) VALUES (?, ?, ?)",
            (datetime.now().isoformat(), price, currency)
        )
        # Limpar dados antigos (manter últimas 24h)
        cutoff = (datetime.now() - timedelta(hours=24)).isoformat()
        conn.execute("DELETE FROM price_history WHERE timestamp < ?", (cutoff,))
        conn.commit()
    finally:
        conn.close()


def get_price_history(hours=24, currency="brl"):
    """Retorna histórico de preços."""
    conn = get_connection()
    try:
        cutoff = (datetime.now() - timedelta(hours=hours)).isoformat()
        rows = conn.execute(
            "SELECT timestamp as time, price FROM price_history WHERE timestamp > ? AND currency = ? ORDER BY timestamp",
            (cutoff, currency)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
