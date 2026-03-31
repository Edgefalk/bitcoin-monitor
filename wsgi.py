"""
WSGI entry point para produção (Gunicorn no Render.com).
Inicializa bot + scheduler automaticamente quando o Gunicorn importa o app.
"""

import asyncio
import threading
import atexit

import config
import database
import price_service
import bot as telegram_bot
from main import app

_initialized = False


def initialize():
    """Inicializa bot e scheduler uma única vez."""
    global _initialized
    if _initialized:
        return
    _initialized = True

    print("[WSGI] Inicializando Bitcoin Monitor...")

    # 1. Banco de dados
    database.init_db()
    print("[DB] OK")

    # 2. Bot Telegram
    bot_app = telegram_bot.create_application()
    bot_loop = asyncio.new_event_loop()

    app.bot_application = bot_app
    app.bot_loop = bot_loop

    def run_bot():
        asyncio.set_event_loop(bot_loop)
        if config.MODE == "webhook" and config.WEBHOOK_URL:
            async def setup():
                await bot_app.initialize()
                await bot_app.start()
                url = f"{config.WEBHOOK_URL}/telegram-webhook"
                await bot_app.bot.set_webhook(url=url)
                print(f"[BOT] Webhook: {url}")
            bot_loop.run_until_complete(setup())
        else:
            async def setup():
                await bot_app.initialize()
                await bot_app.start()
                await bot_app.updater.start_polling(drop_pending_updates=True)
                print("[BOT] Polling iniciado")
            bot_loop.run_until_complete(setup())
        bot_loop.run_forever()

    bot_thread = threading.Thread(target=run_bot, daemon=True)
    bot_thread.start()

    # 3. Scheduler
    from apscheduler.schedulers.background import BackgroundScheduler

    async def send_message(chat_id, text):
        await bot_app.bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML")

    def price_job():
        try:
            future = asyncio.run_coroutine_threadsafe(
                price_service.update_price_and_check_alerts(send_fn=send_message),
                bot_loop,
            )
            future.result(timeout=30)
        except Exception as e:
            print(f"[ERRO] Job: {e}")
            price_service.update_price_sync()

    # Preço inicial
    price_service.update_price_sync()
    print(f"[PRICE] R$ {price_service.current_state['price']:,.2f}")

    scheduler = BackgroundScheduler()
    scheduler.add_job(price_job, "interval", seconds=config.CHECK_INTERVAL, id="price_check")
    scheduler.start()
    atexit.register(lambda: scheduler.shutdown())

    print("[WSGI] Bitcoin Monitor pronto!")


# Inicializar quando o módulo for importado pelo Gunicorn
initialize()
