"""
Bot Telegram para monitoramento de Bitcoin.
Cada usuário pode configurar seus próprios alertas e preço de entrada.
"""

import asyncio
from datetime import datetime

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telegram.constants import ParseMode

import config
import database
import price_service


# ==================== COMANDOS ====================

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /start - Registra usuário e mostra boas-vindas."""
    user = update.effective_user
    database.get_or_create_user(
        chat_id=user.id,
        username=user.username or "",
        first_name=user.first_name or "",
    )

    msg = (
        f"🟠 <b>Bem-vindo ao CRIPTO-ALERTS!</b>\n\n"
        f"Olá, <b>{user.first_name}</b>! 👋\n\n"
        f"Eu monitoro o preço do Bitcoin 24/7 e te aviso quando atingir "
        f"seus alvos de lucro ou oportunidades de compra.\n\n"
        f"<b>🚀 Como começar:</b>\n\n"
        f"1️⃣ Registre sua compra (eu calculo o BTC automaticamente!):\n"
        f"   <code>/compra 5000 15/03/2025</code>\n"
        f"   (comprei R$ 5.000 em 15/03/2025)\n\n"
        f"2️⃣ Ou configure manualmente:\n"
        f"   <code>/configurar 350000 1.0</code>\n"
        f"   (preço de entrada R$ 350.000 e 1.0 BTC)\n\n"
        f"3️⃣ Adicione alertas personalizados:\n"
        f"   <code>/alerta 15</code> → avisa com +15% lucro\n"
        f"   <code>/alerta -8</code> → avisa com -8% queda\n\n"
        f"4️⃣ Veja o preço atual:\n"
        f"   <code>/preco</code>\n\n"
        f"Já criei 5 alertas padrão pra você! Use /alertas pra ver.\n\n"
        f"📋 <b>Todos os comandos:</b> /ajuda"
    )

    await update.message.reply_text(msg, parse_mode=ParseMode.HTML)


async def cmd_ajuda(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /ajuda - Lista todos os comandos."""
    msg = (
        "📋 <b>Comandos Disponíveis</b>\n\n"
        "💰 <b>Investimento:</b>\n"
        "/compra [R$] [data] — Registrar compra (calcula BTC automaticamente!)\n"
        "   Ex: <code>/compra 5000 15/03/2025</code>\n"
        "/preco — Ver preço atual do Bitcoin\n"
        "/carteira — Ver resumo da sua carteira\n"
        "/configurar [preço] [qtd] — Configurar manualmente\n\n"
        "🔔 <b>Alertas:</b>\n"
        "/alertas — Ver seus alertas configurados\n"
        "/alerta [%] — Adicionar novo alerta\n"
        "   Ex: <code>/alerta 10</code> (venda +10%)\n"
        "   Ex: <code>/alerta -5</code> (compra -5%)\n"
        "/resetar — Reativar alertas já disparados\n\n"
        "⚙️ <b>Configurações:</b>\n"
        "/notificacoes — Ativar/desativar notificações\n"
        "/status — Ver suas configurações atuais\n"
        "/ajuda — Esta mensagem\n\n"
        "💡 <b>Dica:</b> Eu verifico o preço a cada minuto e te aviso "
        "automaticamente quando um alerta é atingido!"
    )

    await update.message.reply_text(msg, parse_mode=ParseMode.HTML)


async def cmd_preco(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /preco - Mostra preço atual do Bitcoin."""
    state = price_service.get_state()
    price = state["price"]

    if price <= 0:
        await update.message.reply_text(
            "⏳ Ainda estou buscando o preço... Tente novamente em alguns segundos."
        )
        return

    change = state["change_24h"] or 0
    emoji_change = "📈" if change >= 0 else "📉"

    msg = (
        f"🟠 <b>Bitcoin (BTC)</b>\n\n"
        f"💰 Preço atual: <b>R$ {price:,.2f}</b>\n"
        f"{emoji_change} Variação 24h: <b>{change:+.2f}%</b>\n"
    )

    # Se o usuário tem preço de entrada, mostra lucro
    user = database.get_user(update.effective_user.id)
    if user and user["entry_price"] > 0:
        profit, pct, total_val, total_inv = price_service.calculate_profit(
            user["entry_price"], price, user["btc_amount"]
        )
        emoji_profit = "🟢" if pct >= 0 else "🔴"
        currency = user["currency"].upper()

        msg += (
            f"\n<b>Sua Posição:</b>\n"
            f"📌 Entrada: {price_service.format_currency(user['entry_price'], currency)}\n"
            f"{emoji_profit} Lucro: <b>{pct:+.2f}%</b> "
            f"({price_service.format_currency(profit, currency)})\n"
            f"💼 Valor total: {price_service.format_currency(total_val, currency)}\n"
        )

    if state["last_update"]:
        dt = datetime.fromisoformat(state["last_update"])
        msg += f"\n⏰ Atualizado: {dt.strftime('%H:%M:%S')}"

    await update.message.reply_text(msg, parse_mode=ParseMode.HTML)


async def cmd_carteira(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /carteira - Resumo detalhado da carteira."""
    user = database.get_user(update.effective_user.id)
    if not user:
        await update.message.reply_text("Use /start primeiro para se registrar.")
        return

    state = price_service.get_state()
    price = state["price"]
    currency = user["currency"].upper()

    if user["entry_price"] <= 0:
        await update.message.reply_text(
            "⚠️ Voce ainda nao registrou nenhuma compra.\n\n"
            "Use: <code>/compra 5000 15/03/2025</code>\n"
            "(quanto gastou em reais e a data)\n\n"
            "Ou configure manualmente:\n"
            "<code>/configurar 350000 1.0</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    profit, pct, total_val, total_inv = price_service.calculate_profit(
        user["entry_price"], price, user["btc_amount"]
    )

    emoji = "🟢" if pct >= 0 else "🔴"

    # Info da compra original
    purchase_info = ""
    if user.get("purchase_brl") and user["purchase_brl"] > 0:
        purchase_info = (
            f"\n📅 Data da compra: {user.get('purchase_date', 'N/A')}\n"
            f"💵 Valor pago: {price_service.format_currency(user['purchase_brl'], currency)}\n"
        )

    msg = (
        f"💼 <b>Sua Carteira Bitcoin</b>\n\n"
        f"🪙 Quantidade: <b>{user['btc_amount']:.8f} BTC</b>\n"
        f"📌 Preco de entrada: {price_service.format_currency(user['entry_price'], currency)}\n"
        f"💰 Preco atual: <b>{price_service.format_currency(price, currency)}</b>\n"
        f"{purchase_info}\n"
        f"💵 Total investido: {price_service.format_currency(total_inv, currency)}\n"
        f"💎 Valor atual: <b>{price_service.format_currency(total_val, currency)}</b>\n\n"
        f"{emoji} Lucro/Prejuizo: <b>{price_service.format_currency(profit, currency)}</b>\n"
        f"{emoji} Variacao: <b>{pct:+.2f}%</b>\n\n"
        f"🔔 Notificacoes: {'✅ Ativadas' if user['notifications_enabled'] else '❌ Desativadas'}"
    )

    await update.message.reply_text(msg, parse_mode=ParseMode.HTML)


async def cmd_configurar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /configurar [preço] [quantidade] - Configura investimento."""
    user_id = update.effective_user.id
    args = context.args

    if not args:
        user = database.get_user(user_id)
        current = ""
        if user and user["entry_price"] > 0:
            current = (
                f"\n<b>Configuração atual:</b>\n"
                f"📌 Preço de entrada: R$ {user['entry_price']:,.2f}\n"
                f"🪙 Quantidade: {user['btc_amount']} BTC\n"
            )

        await update.message.reply_text(
            f"⚙️ <b>Como configurar:</b>\n\n"
            f"<code>/configurar [preço] [quantidade]</code>\n\n"
            f"<b>Exemplos:</b>\n"
            f"• <code>/configurar 350000</code>\n"
            f"  Define preço de entrada R$ 350.000 (mantém qtd atual)\n\n"
            f"• <code>/configurar 350000 1.5</code>\n"
            f"  Define preço R$ 350.000 e 1.5 BTC\n\n"
            f"• <code>/configurar 0 0.5</code>\n"
            f"  Mantém preço atual e muda qtd para 0.5 BTC"
            f"{current}",
            parse_mode=ParseMode.HTML,
        )
        return

    try:
        entry_price = float(args[0].replace(",", "."))
        btc_amount = float(args[1].replace(",", ".")) if len(args) > 1 else None

        updates = {}
        if entry_price > 0:
            updates["entry_price"] = entry_price
        if btc_amount is not None and btc_amount > 0:
            updates["btc_amount"] = btc_amount

        if not updates:
            await update.message.reply_text("⚠️ Valores inválidos. Use números positivos.")
            return

        database.update_user(user_id, **updates)
        user = database.get_user(user_id)

        msg = (
            f"✅ <b>Configuração salva!</b>\n\n"
            f"📌 Preço de entrada: R$ {user['entry_price']:,.2f}\n"
            f"🪙 Quantidade: {user['btc_amount']} BTC\n"
            f"💵 Total investido: R$ {user['entry_price'] * user['btc_amount']:,.2f}\n\n"
            f"Agora vou te avisar quando seus alertas forem atingidos! 🔔"
        )

        await update.message.reply_text(msg, parse_mode=ParseMode.HTML)

    except (ValueError, IndexError):
        await update.message.reply_text(
            "⚠️ Formato inválido.\n\nUse: <code>/configurar 350000 1.0</code>",
            parse_mode=ParseMode.HTML,
        )


async def cmd_compra(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /compra [valor_brl] [data] - Registra compra e calcula BTC automaticamente."""
    user_id = update.effective_user.id
    args = context.args

    if not args or len(args) < 2:
        await update.message.reply_text(
            "🛒 <b>Registrar Compra de Bitcoin</b>\n\n"
            "Informe quanto gastou em reais e a data da compra.\n"
            "Eu busco o preço do BTC naquele dia e calculo automaticamente!\n\n"
            "<b>Formato:</b>\n"
            "<code>/compra [valor_em_reais] [data]</code>\n\n"
            "<b>Exemplos:</b>\n"
            "• <code>/compra 5000 15/03/2025</code>\n"
            "  Comprou R$ 5.000 em 15/03/2025\n\n"
            "• <code>/compra 10000 01/01/2024</code>\n"
            "  Comprou R$ 10.000 em 01/01/2024\n\n"
            "💡 O preço do BTC na data informada será consultado\n"
            "e a quantidade de BTC será calculada automaticamente.",
            parse_mode=ParseMode.HTML,
        )
        return

    try:
        valor_brl = float(args[0].replace(",", "."))
        if valor_brl <= 0:
            await update.message.reply_text("⚠️ O valor precisa ser positivo.")
            return

        # Parsear data nos formatos DD/MM/YYYY ou DD-MM-YYYY
        date_input = args[1].replace("-", "/")
        parts = date_input.split("/")
        if len(parts) != 3:
            raise ValueError("Formato de data invalido")

        day, month, year = int(parts[0]), int(parts[1]), int(parts[2])
        purchase_date = datetime(year, month, day)

        # Validar que nao e data futura
        if purchase_date.date() > datetime.now().date():
            await update.message.reply_text("⚠️ A data nao pode ser no futuro.")
            return

        # Formato CoinGecko: DD-MM-YYYY
        coingecko_date = f"{day:02d}-{month:02d}-{year}"
        date_display = f"{day:02d}/{month:02d}/{year}"

        await update.message.reply_text(
            f"⏳ Buscando preco do Bitcoin em {date_display}...",
            parse_mode=ParseMode.HTML,
        )

        # Buscar preco historico
        historical_price = price_service.fetch_historical_price(coingecko_date, "brl")

        if historical_price is None:
            await update.message.reply_text(
                "❌ Nao consegui buscar o preco dessa data.\n"
                "Verifique se a data esta correta e tente novamente.\n\n"
                "💡 A data deve ser no formato DD/MM/AAAA e nao pode ser hoje.",
                parse_mode=ParseMode.HTML,
            )
            return

        # Calcular quantidade de BTC
        btc_amount = valor_brl / historical_price

        # Salvar no banco
        database.update_user(
            user_id,
            entry_price=historical_price,
            btc_amount=btc_amount,
            purchase_brl=valor_brl,
            purchase_date=date_display,
        )

        # Calcular situacao atual
        state = price_service.get_state()
        current_price = state["price"]
        current_value = btc_amount * current_price if current_price > 0 else 0
        profit = current_value - valor_brl
        profit_pct = ((current_price - historical_price) / historical_price * 100) if historical_price > 0 else 0
        emoji = "🟢" if profit >= 0 else "🔴"

        msg = (
            f"✅ <b>Compra registrada com sucesso!</b>\n\n"
            f"📅 Data da compra: <b>{date_display}</b>\n"
            f"💵 Valor investido: <b>R$ {valor_brl:,.2f}</b>\n"
            f"📌 Preco do BTC na data: <b>R$ {historical_price:,.2f}</b>\n"
            f"🪙 Quantidade de BTC: <b>{btc_amount:.8f} BTC</b>\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"📊 <b>Situacao Atual:</b>\n"
            f"💰 Preco atual: R$ {current_price:,.2f}\n"
            f"💎 Valor atual: R$ {current_value:,.2f}\n"
            f"{emoji} Lucro/Prejuizo: <b>R$ {profit:+,.2f}</b> ({profit_pct:+.2f}%)\n\n"
            f"🔔 Seus alertas estao ativos! Vou te avisar automaticamente."
        )

        await update.message.reply_text(msg, parse_mode=ParseMode.HTML)

    except ValueError:
        await update.message.reply_text(
            "⚠️ Formato invalido.\n\n"
            "Use: <code>/compra 5000 15/03/2025</code>\n"
            "(valor em reais e data DD/MM/AAAA)",
            parse_mode=ParseMode.HTML,
        )


async def cmd_alertas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /alertas - Lista alertas do usuário."""
    user_id = update.effective_user.id
    user = database.get_user(user_id)
    alerts = database.get_alerts(user_id)

    if not alerts:
        await update.message.reply_text(
            "📭 Você não tem alertas configurados.\n\n"
            "Adicione com: <code>/alerta 10</code> (lucro +10%)\n"
            "Ou: <code>/alerta -5</code> (queda -5%)",
            parse_mode=ParseMode.HTML,
        )
        return

    entry = user["entry_price"] if user else 0
    currency = user["currency"].upper() if user else "BRL"

    msg = "🔔 <b>Seus Alertas</b>\n\n"

    for alert in alerts:
        emoji = "🟢" if alert["percent"] > 0 else "🔴"
        status = "✅ Enviado" if alert["notified"] else "⏳ Aguardando"
        target = ""
        if entry > 0:
            target_price = entry * (1 + alert["percent"] / 100)
            target = f" → {price_service.format_currency(target_price, currency)}"

        msg += f"{emoji} <b>{alert['name']}</b>{target}\n   {status}\n\n"

    # Botões inline
    keyboard = [
        [
            InlineKeyboardButton("🔄 Resetar Alertas", callback_data="reset_alerts"),
            InlineKeyboardButton("🗑 Limpar Todos", callback_data="clear_alerts"),
        ]
    ]

    # Botões de deletar individual
    for alert in alerts:
        keyboard.append([
            InlineKeyboardButton(
                f"❌ Remover: {alert['name']}",
                callback_data=f"del_alert_{alert['id']}"
            )
        ])

    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(msg, parse_mode=ParseMode.HTML, reply_markup=reply_markup)


async def cmd_alerta(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /alerta [%] - Adiciona novo alerta."""
    user_id = update.effective_user.id
    args = context.args

    if not args:
        await update.message.reply_text(
            "🔔 <b>Adicionar Alerta</b>\n\n"
            "Use: <code>/alerta [percentual]</code>\n\n"
            "<b>Exemplos:</b>\n"
            "• <code>/alerta 5</code> → Avisa com +5% de lucro\n"
            "• <code>/alerta 10</code> → Avisa com +10% de lucro\n"
            "• <code>/alerta -5</code> → Avisa com -5% de queda\n"
            "• <code>/alerta -15</code> → Avisa com -15% de queda\n\n"
            "💡 Positivo = oportunidade de venda\n"
            "💡 Negativo = oportunidade de compra",
            parse_mode=ParseMode.HTML,
        )
        return

    try:
        percent = float(args[0].replace(",", "."))
        if percent == 0:
            await update.message.reply_text("⚠️ O percentual não pode ser zero.")
            return

        if percent > 0:
            name = f"Lucro {percent:g}%"
            alert_type = "sell"
            action = "venda"
        else:
            name = f"Queda {percent:g}%"
            alert_type = "buy"
            action = "compra"

        # Verificar se já tem nome personalizado
        if len(args) > 1:
            name = " ".join(args[1:])

        database.add_alert(user_id, name, percent, alert_type)

        user = database.get_user(user_id)
        target_info = ""
        if user and user["entry_price"] > 0:
            target_price = user["entry_price"] * (1 + percent / 100)
            target_info = f"\n🎯 Preço alvo: R$ {target_price:,.2f}"

        await update.message.reply_text(
            f"✅ <b>Alerta adicionado!</b>\n\n"
            f"📊 {name}\n"
            f"📐 Variação: {percent:+g}% (oportunidade de {action})"
            f"{target_info}\n\n"
            f"Vou te avisar quando esse alvo for atingido! 🔔",
            parse_mode=ParseMode.HTML,
        )

    except ValueError:
        await update.message.reply_text(
            "⚠️ Formato inválido. Use um número.\n"
            "Exemplo: <code>/alerta 10</code>",
            parse_mode=ParseMode.HTML,
        )


async def cmd_resetar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /resetar - Reativa alertas já disparados."""
    user_id = update.effective_user.id
    database.reset_alerts(user_id)
    await update.message.reply_text(
        "🔄 <b>Alertas resetados!</b>\n\n"
        "Todos os seus alertas foram reativados e serão "
        "disparados novamente quando os alvos forem atingidos.",
        parse_mode=ParseMode.HTML,
    )


async def cmd_notificacoes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /notificacoes - Ativa/desativa notificações."""
    user_id = update.effective_user.id
    user = database.get_user(user_id)

    if not user:
        await update.message.reply_text("Use /start primeiro.")
        return

    # Toggle
    new_status = 0 if user["notifications_enabled"] else 1
    database.update_user(user_id, notifications_enabled=new_status)

    if new_status:
        msg = "🔔 <b>Notificações ATIVADAS!</b>\n\nVou te avisar quando seus alertas forem atingidos."
    else:
        msg = "🔕 <b>Notificações DESATIVADAS.</b>\n\nVocê não receberá mais alertas automáticos."

    await update.message.reply_text(msg, parse_mode=ParseMode.HTML)


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /status - Mostra configurações do usuário."""
    user_id = update.effective_user.id
    user = database.get_user(user_id)

    if not user:
        await update.message.reply_text("Use /start primeiro.")
        return

    alerts = database.get_alerts(user_id)
    pending = sum(1 for a in alerts if not a["notified"])
    triggered = sum(1 for a in alerts if a["notified"])

    msg = (
        f"⚙️ <b>Suas Configurações</b>\n\n"
        f"📌 Preço de entrada: R$ {user['entry_price']:,.2f}\n"
        f"🪙 Quantidade BTC: {user['btc_amount']}\n"
        f"💱 Moeda: {user['currency'].upper()}\n"
        f"🔔 Notificações: {'✅ Ativas' if user['notifications_enabled'] else '❌ Inativas'}\n\n"
        f"📊 <b>Alertas:</b>\n"
        f"   Total: {len(alerts)}\n"
        f"   Aguardando: {pending}\n"
        f"   Disparados: {triggered}\n\n"
        f"📅 Membro desde: {user['created_at'][:10] if user['created_at'] else 'N/A'}"
    )

    await update.message.reply_text(msg, parse_mode=ParseMode.HTML)


# ==================== CALLBACKS (Botões Inline) ====================

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Processa cliques em botões inline."""
    query = update.callback_query
    user_id = query.from_user.id
    data = query.data

    await query.answer()

    if data == "reset_alerts":
        database.reset_alerts(user_id)
        await query.edit_message_text(
            "🔄 Alertas resetados! Use /alertas para ver.",
            parse_mode=ParseMode.HTML,
        )

    elif data == "clear_alerts":
        alerts = database.get_alerts(user_id)
        for alert in alerts:
            database.delete_alert(alert["id"], user_id)
        await query.edit_message_text(
            "🗑 Todos os alertas foram removidos.\n"
            "Use <code>/alerta [%]</code> para criar novos.",
            parse_mode=ParseMode.HTML,
        )

    elif data.startswith("del_alert_"):
        alert_id = int(data.replace("del_alert_", ""))
        database.delete_alert(alert_id, user_id)
        await query.edit_message_text(
            "✅ Alerta removido! Use /alertas para ver os restantes.",
            parse_mode=ParseMode.HTML,
        )


# ==================== MENSAGENS GENÉRICAS ====================

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Responde a mensagens que não são comandos."""
    await update.message.reply_text(
        "🤖 Não entendi... Use /ajuda para ver os comandos disponíveis.",
        parse_mode=ParseMode.HTML,
    )


# ==================== CRIAÇÃO DO BOT ====================

def create_application():
    """Cria e configura a Application do bot Telegram."""
    application = Application.builder().token(config.BOT_TOKEN).build()

    # Comandos
    application.add_handler(CommandHandler("start", cmd_start))
    application.add_handler(CommandHandler("ajuda", cmd_ajuda))
    application.add_handler(CommandHandler("help", cmd_ajuda))
    application.add_handler(CommandHandler("preco", cmd_preco))
    application.add_handler(CommandHandler("price", cmd_preco))
    application.add_handler(CommandHandler("carteira", cmd_carteira))
    application.add_handler(CommandHandler("wallet", cmd_carteira))
    application.add_handler(CommandHandler("compra", cmd_compra))
    application.add_handler(CommandHandler("buy", cmd_compra))
    application.add_handler(CommandHandler("configurar", cmd_configurar))
    application.add_handler(CommandHandler("config", cmd_configurar))
    application.add_handler(CommandHandler("alertas", cmd_alertas))
    application.add_handler(CommandHandler("alerta", cmd_alerta))
    application.add_handler(CommandHandler("alert", cmd_alerta))
    application.add_handler(CommandHandler("resetar", cmd_resetar))
    application.add_handler(CommandHandler("reset", cmd_resetar))
    application.add_handler(CommandHandler("notificacoes", cmd_notificacoes))
    application.add_handler(CommandHandler("status", cmd_status))

    # Callbacks (botões inline)
    application.add_handler(CallbackQueryHandler(handle_callback))

    # Mensagens genéricas
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    return application
