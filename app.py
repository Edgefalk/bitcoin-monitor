"""
Bitcoin Price Monitor - Monitoramento de preço do Bitcoin com alertas.
Roda localmente e envia notificações via Telegram.
"""

import json
import os
import time
import threading
from datetime import datetime, timedelta
from pathlib import Path

import requests
from flask import Flask, render_template, jsonify, request
from apscheduler.schedulers.background import BackgroundScheduler

app = Flask(__name__)

# Arquivo de configuração
CONFIG_FILE = Path(__file__).parent / "config.json"
HISTORY_FILE = Path(__file__).parent / "price_history.json"

# Configuração padrão
DEFAULT_CONFIG = {
    "entry_price": 0.0,
    "btc_amount": 1.0,
    "currency": "brl",
    "alert_targets": [
        {"name": "Lucro 5%", "percent": 5.0, "type": "sell", "active": True, "notified": False},
        {"name": "Lucro 10%", "percent": 10.0, "type": "sell", "active": True, "notified": False},
        {"name": "Lucro 20%", "percent": 20.0, "type": "sell", "active": True, "notified": False},
        {"name": "Queda -5%", "percent": -5.0, "type": "buy", "active": True, "notified": False},
        {"name": "Queda -10%", "percent": -10.0, "type": "buy", "active": True, "notified": False},
    ],
    "telegram_bot_token": "",
    "telegram_chat_id": "",
    "check_interval_seconds": 60,
    "notifications_enabled": False,
}

# Estado global
state = {
    "current_price": 0.0,
    "price_24h_ago": 0.0,
    "price_change_24h": 0.0,
    "last_update": None,
    "history": [],
    "error": None,
}


def load_config():
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
        # Mescla com defaults para campos novos
        config = {**DEFAULT_CONFIG, **saved}
        return config
    return DEFAULT_CONFIG.copy()


def save_config(config):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)


def load_history():
    if HISTORY_FILE.exists():
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_history(history):
    # Manter apenas últimas 24h de dados (1440 pontos a cada minuto)
    cutoff = (datetime.now() - timedelta(hours=24)).isoformat()
    history = [h for h in history if h["time"] > cutoff]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f)
    return history


def fetch_bitcoin_price(currency="brl"):
    """Busca preço atual do Bitcoin via CoinGecko API (gratuita, sem API key)."""
    try:
        url = "https://api.coingecko.com/api/v3/simple/price"
        params = {
            "ids": "bitcoin",
            "vs_currencies": currency,
            "include_24hr_change": "true",
        }
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        price = data["bitcoin"][currency]
        change_key = f"{currency}_24h_change"
        change_24h = data["bitcoin"].get(change_key, 0.0)
        return price, change_24h
    except Exception as e:
        print(f"[ERRO] Falha ao buscar preço: {e}")
        return None, None


def send_telegram_message(config, message):
    """Envia mensagem via Telegram Bot."""
    token = config.get("telegram_bot_token", "")
    chat_id = config.get("telegram_chat_id", "")
    if not token or not chat_id:
        return False
    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = {
            "chat_id": chat_id,
            "text": message,
            "parse_mode": "HTML",
        }
        resp = requests.post(url, json=payload, timeout=10)
        return resp.status_code == 200
    except Exception as e:
        print(f"[ERRO] Telegram: {e}")
        return False


def check_alerts(config, price):
    """Verifica alertas e envia notificações quando necessário."""
    if not config.get("notifications_enabled") or price <= 0 or config["entry_price"] <= 0:
        return

    entry = config["entry_price"]
    changed = False

    for alert in config["alert_targets"]:
        if not alert["active"] or alert.get("notified", False):
            continue

        target_price = entry * (1 + alert["percent"] / 100)

        triggered = False
        if alert["percent"] > 0 and price >= target_price:
            triggered = True
        elif alert["percent"] < 0 and price <= target_price:
            triggered = True

        if triggered:
            profit = (price - entry) * config["btc_amount"]
            pct = ((price - entry) / entry) * 100

            currency = config["currency"].upper()
            emoji = "🟢" if pct > 0 else "🔴"
            action = "VENDA" if alert["type"] == "sell" else "COMPRA"

            msg = (
                f"{emoji} <b>ALERTA BITCOIN - Oportunidade de {action}!</b>\n\n"
                f"📊 <b>{alert['name']}</b> atingido!\n"
                f"💰 Preço atual: {currency} {price:,.2f}\n"
                f"📈 Seu preço de entrada: {currency} {entry:,.2f}\n"
                f"{'📈' if pct > 0 else '📉'} Variação: {pct:+.2f}%\n"
                f"💵 Lucro/Prejuízo: {currency} {profit:+,.2f}\n"
                f"🪙 Quantidade BTC: {config['btc_amount']}\n"
                f"⏰ {datetime.now().strftime('%d/%m/%Y %H:%M')}"
            )

            if send_telegram_message(config, msg):
                alert["notified"] = True
                changed = True
                print(f"[ALERTA] Notificação enviada: {alert['name']}")

    if changed:
        save_config(config)


def update_price():
    """Job que atualiza o preço periodicamente."""
    config = load_config()
    price, change_24h = fetch_bitcoin_price(config["currency"])

    if price is not None:
        state["current_price"] = price
        state["price_change_24h"] = change_24h or 0.0
        state["last_update"] = datetime.now().isoformat()
        state["error"] = None

        # Salvar no histórico
        history = load_history()
        history.append({
            "time": datetime.now().isoformat(),
            "price": price,
        })
        state["history"] = save_history(history)

        # Verificar alertas
        check_alerts(config, price)
    else:
        state["error"] = "Falha ao buscar preço. Tentando novamente..."


# ==================== ROTAS ====================

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def api_status():
    config = load_config()
    entry = config["entry_price"]
    amount = config["btc_amount"]
    price = state["current_price"]

    profit = 0
    profit_pct = 0
    total_value = 0
    total_invested = 0

    if entry > 0 and price > 0:
        profit_pct = ((price - entry) / entry) * 100
        profit = (price - entry) * amount
        total_value = price * amount
        total_invested = entry * amount

    return jsonify({
        "current_price": price,
        "price_change_24h": state["price_change_24h"],
        "last_update": state["last_update"],
        "error": state["error"],
        "entry_price": entry,
        "btc_amount": amount,
        "profit": profit,
        "profit_pct": profit_pct,
        "total_value": total_value,
        "total_invested": total_invested,
        "currency": config["currency"].upper(),
        "notifications_enabled": config.get("notifications_enabled", False),
    })


@app.route("/api/config", methods=["GET"])
def api_get_config():
    config = load_config()
    # Ocultar token do Telegram na resposta
    safe_config = {**config}
    if safe_config.get("telegram_bot_token"):
        safe_config["telegram_bot_token"] = "••••" + safe_config["telegram_bot_token"][-6:]
    return jsonify(safe_config)


@app.route("/api/config", methods=["POST"])
def api_save_config():
    data = request.json
    config = load_config()

    if "entry_price" in data:
        config["entry_price"] = float(data["entry_price"])
    if "btc_amount" in data:
        config["btc_amount"] = float(data["btc_amount"])
    if "currency" in data:
        config["currency"] = data["currency"]
    if "telegram_bot_token" in data and not data["telegram_bot_token"].startswith("••••"):
        config["telegram_bot_token"] = data["telegram_bot_token"]
    if "telegram_chat_id" in data:
        config["telegram_chat_id"] = data["telegram_chat_id"]
    if "notifications_enabled" in data:
        config["notifications_enabled"] = bool(data["notifications_enabled"])
    if "check_interval_seconds" in data:
        config["check_interval_seconds"] = max(30, int(data["check_interval_seconds"]))
    if "alert_targets" in data:
        config["alert_targets"] = data["alert_targets"]

    save_config(config)
    return jsonify({"ok": True})


@app.route("/api/alerts/reset", methods=["POST"])
def api_reset_alerts():
    """Reseta o status 'notified' de todos os alertas."""
    config = load_config()
    for alert in config["alert_targets"]:
        alert["notified"] = False
    save_config(config)
    return jsonify({"ok": True})


@app.route("/api/test-telegram", methods=["POST"])
def api_test_telegram():
    """Envia mensagem de teste no Telegram."""
    config = load_config()
    msg = (
        "✅ <b>Teste do Bitcoin Monitor</b>\n\n"
        "Seu bot está configurado corretamente!\n"
        f"⏰ {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    )
    success = send_telegram_message(config, msg)
    return jsonify({"ok": success})


@app.route("/api/history")
def api_history():
    history = load_history()
    return jsonify(history)


# ==================== INICIALIZAÇÃO ====================

def start_scheduler():
    config = load_config()
    interval = config.get("check_interval_seconds", 60)

    scheduler = BackgroundScheduler()
    scheduler.add_job(update_price, "interval", seconds=interval, id="price_update")
    scheduler.start()

    # Buscar preço imediatamente
    update_price()


if __name__ == "__main__":
    print("=" * 50)
    print("  BITCOIN MONITOR")
    print("  Acesse: http://localhost:5000")
    print("=" * 50)

    start_scheduler()
    app.run(host="0.0.0.0", port=5000, debug=False)
