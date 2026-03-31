"""
Serviço de monitoramento de preço do Bitcoin.
Busca preços, gerencia histórico e dispara alertas.
"""

import requests
from datetime import datetime, timedelta

import config
import database

# Estado global do preço atual (compartilhado entre Flask e Bot)
current_state = {
    "price": 0.0,
    "change_24h": 0.0,
    "last_update": None,
    "error": None,
}


def fetch_bitcoin_price(currency="brl"):
    """Busca preço atual do Bitcoin via CoinGecko API (gratuita)."""
    try:
        url = f"{config.COINGECKO_URL}/simple/price"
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


def fetch_historical_price(date_str, currency="brl"):
    """
    Busca preco do Bitcoin em uma data especifica via CoinGecko.
    date_str: formato DD-MM-YYYY (formato CoinGecko)
    Retorna o preco ou None em caso de erro.
    """
    try:
        url = f"{config.COINGECKO_URL}/coins/bitcoin/history"
        params = {"date": date_str, "localization": "false"}
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        price = data["market_data"]["current_price"][currency]
        return price
    except Exception as e:
        print(f"[ERRO] Falha ao buscar preco historico ({date_str}): {e}")
        return None


def get_state():
    """Retorna estado atual do preço."""
    return current_state.copy()


def format_currency(value, currency="BRL"):
    """Formata valor monetário."""
    if currency.upper() == "BRL":
        return f"R$ {value:,.2f}"
    elif currency.upper() == "USD":
        return f"$ {value:,.2f}"
    elif currency.upper() == "EUR":
        return f"€ {value:,.2f}"
    return f"{value:,.2f}"


def calculate_profit(entry_price, current_price, btc_amount):
    """Calcula lucro/prejuízo."""
    if entry_price <= 0 or current_price <= 0:
        return 0.0, 0.0, 0.0, 0.0

    profit_per_btc = current_price - entry_price
    profit_total = profit_per_btc * btc_amount
    profit_pct = ((current_price - entry_price) / entry_price) * 100
    total_value = current_price * btc_amount

    return profit_total, profit_pct, total_value, entry_price * btc_amount


async def check_user_alerts(user, price, send_fn):
    """
    Verifica alertas de um usuário e envia notificações.
    send_fn: async function(chat_id, message) para enviar mensagem.
    """
    if price <= 0 or user["entry_price"] <= 0:
        return

    entry = user["entry_price"]
    alerts = database.get_pending_alerts_for_user(user["chat_id"])
    currency = user["currency"].upper()

    for alert in alerts:
        target_price = entry * (1 + alert["percent"] / 100)

        triggered = False
        if alert["percent"] > 0 and price >= target_price:
            triggered = True
        elif alert["percent"] < 0 and price <= target_price:
            triggered = True

        if triggered:
            profit_total, profit_pct, total_value, total_invested = calculate_profit(
                entry, price, user["btc_amount"]
            )

            emoji = "🟢" if profit_pct > 0 else "🔴"
            action = "VENDA" if alert["type"] == "sell" else "COMPRA"

            msg = (
                f"{emoji} <b>ALERTA BITCOIN — Oportunidade de {action}!</b>\n\n"
                f"📊 <b>{alert['name']}</b> atingido!\n\n"
                f"💰 Preço atual: <b>{format_currency(price, currency)}</b>\n"
                f"📌 Seu preço de entrada: {format_currency(entry, currency)}\n"
                f"🎯 Preço alvo: {format_currency(target_price, currency)}\n\n"
                f"{'📈' if profit_pct > 0 else '📉'} Variação: <b>{profit_pct:+.2f}%</b>\n"
                f"💵 Lucro/Prejuízo: <b>{format_currency(profit_total, currency)}</b>\n"
                f"🪙 Quantidade: {user['btc_amount']} BTC\n"
                f"💼 Valor total: {format_currency(total_value, currency)}\n\n"
                f"⏰ {datetime.now().strftime('%d/%m/%Y %H:%M')}"
            )

            try:
                await send_fn(user["chat_id"], msg)
                database.mark_alert_notified(alert["id"])
                print(f"[ALERTA] Notificação enviada para {user['chat_id']}: {alert['name']}")
            except Exception as e:
                print(f"[ERRO] Falha ao enviar alerta para {user['chat_id']}: {e}")


async def update_price_and_check_alerts(send_fn=None):
    """
    Job principal: atualiza preço e verifica todos os alertas.
    send_fn: async function(chat_id, message) para enviar via Telegram.
    """
    price, change_24h = fetch_bitcoin_price("brl")

    if price is not None:
        current_state["price"] = price
        current_state["change_24h"] = change_24h or 0.0
        current_state["last_update"] = datetime.now().isoformat()
        current_state["error"] = None

        # Salvar no histórico
        database.add_price_point(price, "brl")

        # Verificar alertas de todos os usuários
        if send_fn:
            users = database.get_all_users_with_notifications()
            for user in users:
                await check_user_alerts(user, price, send_fn)
    else:
        current_state["error"] = "Falha ao buscar preço. Tentando novamente..."


def update_price_sync():
    """Versão síncrona para o scheduler (sem alertas Telegram)."""
    price, change_24h = fetch_bitcoin_price("brl")

    if price is not None:
        current_state["price"] = price
        current_state["change_24h"] = change_24h or 0.0
        current_state["last_update"] = datetime.now().isoformat()
        current_state["error"] = None
        database.add_price_point(price, "brl")
    else:
        current_state["error"] = "Falha ao buscar preço. Tentando novamente..."
