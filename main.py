"""
Bitcoin Monitor - Ponto de entrada principal.
Integra Flask (dashboard web) + Telegram Bot + Scheduler de preços.
"""

import asyncio
import threading
import json
from datetime import datetime

from flask import Flask, render_template, jsonify, request
from apscheduler.schedulers.background import BackgroundScheduler
from telegram import Update, Bot

import config
import database
import price_service
import bot as telegram_bot

# ==================== FLASK APP ====================

app = Flask(__name__)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def api_status():
    state = price_service.get_state()
    total_users = database.get_total_users()

    return jsonify({
        "current_price": state["price"],
        "price_change_24h": state["change_24h"],
        "last_update": state["last_update"],
        "error": state["error"],
        "total_users": total_users,
        "currency": "BRL",
    })


@app.route("/api/history")
def api_history():
    history = database.get_price_history(hours=24)
    return jsonify(history)


@app.route("/api/health")
def api_health():
    """Endpoint de saúde para manter o serviço ativo."""
    return jsonify({"status": "ok", "time": datetime.now().isoformat()})


# Webhook do Telegram (produção)
@app.route("/telegram-webhook", methods=["POST"])
def telegram_webhook():
    """Recebe updates do Telegram via webhook."""
    if not hasattr(app, "bot_application"):
        return "Bot not initialized", 503

    try:
        data = request.get_json(force=True)
        update = Update.de_json(data, app.bot_application.bot)

        # Enfileirar o update para processamento assíncrono
        asyncio.run_coroutine_threadsafe(
            app.bot_application.process_update(update),
            app.bot_loop,
        )
        return "ok", 200
    except Exception as e:
        print(f"[ERRO] Webhook: {e}")
        return "error", 500


# ==================== SCHEDULER ====================

def create_scheduler(bot_app, loop):
    """Cria o scheduler que verifica preços e dispara alertas."""

    async def send_message(chat_id, text):
        """Função para enviar mensagem via bot."""
        await bot_app.bot.send_message(
            chat_id=chat_id,
            text=text,
            parse_mode="HTML",
        )

    def job():
        """Job síncrono que roda a verificação assíncrona."""
        try:
            future = asyncio.run_coroutine_threadsafe(
                price_service.update_price_and_check_alerts(send_fn=send_message),
                loop,
            )
            future.result(timeout=30)
        except Exception as e:
            print(f"[ERRO] Job de preço: {e}")
            # Fallback: ao menos atualizar o preço
            price_service.update_price_sync()

    scheduler = BackgroundScheduler()
    scheduler.add_job(job, "interval", seconds=config.CHECK_INTERVAL, id="price_check")
    return scheduler, job


# ==================== INICIALIZAÇÃO ====================

def run_bot_polling(bot_app, loop):
    """Roda o bot em modo polling (desenvolvimento local)."""
    asyncio.set_event_loop(loop)
    loop.run_until_complete(bot_app.initialize())
    loop.run_until_complete(bot_app.start())
    loop.run_until_complete(
        bot_app.updater.start_polling(drop_pending_updates=True)
    )
    loop.run_forever()


def run_bot_webhook_setup(bot_app, loop):
    """Configura o bot para modo webhook (produção)."""
    asyncio.set_event_loop(loop)

    async def setup():
        await bot_app.initialize()
        await bot_app.start()
        webhook_url = f"{config.WEBHOOK_URL}/telegram-webhook"
        await bot_app.bot.set_webhook(url=webhook_url)
        print(f"[BOT] Webhook configurado: {webhook_url}")

    loop.run_until_complete(setup())
    loop.run_forever()


def main():
    print("=" * 55)
    print("  [BTC] BITCOIN MONITOR")
    print(f"  Modo: {config.MODE.upper()}")
    print(f"  Dashboard: http://localhost:{config.PORT}")
    print("=" * 55)

    # 1. Inicializar banco de dados
    database.init_db()
    print("[DB] Banco de dados inicializado")

    # 2. Criar bot Telegram
    bot_app = telegram_bot.create_application()
    bot_loop = asyncio.new_event_loop()

    # Guardar referências no Flask app
    app.bot_application = bot_app
    app.bot_loop = bot_loop

    # 3. Iniciar bot em thread separada
    if config.MODE == "webhook":
        bot_thread = threading.Thread(
            target=run_bot_webhook_setup,
            args=(bot_app, bot_loop),
            daemon=True,
        )
    else:
        bot_thread = threading.Thread(
            target=run_bot_polling,
            args=(bot_app, bot_loop),
            daemon=True,
        )

    bot_thread.start()
    print(f"[BOT] Telegram bot iniciado ({config.MODE})")

    # 4. Criar e iniciar scheduler
    scheduler, initial_job = create_scheduler(bot_app, bot_loop)

    # Buscar preço imediatamente (de forma síncrona para o primeiro load)
    price_service.update_price_sync()
    print(f"[PRICE] Preço inicial carregado: R$ {price_service.current_state['price']:,.2f}")

    scheduler.start()
    print(f"[SCHEDULER] Verificando preço a cada {config.CHECK_INTERVAL}s")

    # 5. Iniciar Flask
    print(f"\n>>> Tudo pronto! Acesse http://localhost:{config.PORT}\n")
    app.run(host="0.0.0.0", port=config.PORT, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
