"""
Configuração centralizada do Bitcoin Monitor.
Carrega variáveis de ambiente com fallbacks para desenvolvimento local.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Diretório base do projeto
BASE_DIR = Path(__file__).parent

# Telegram Bot
BOT_TOKEN = os.getenv("BOT_TOKEN", "8276326231:AAGjpaqXd9HQ7NzTfaWVY8sffYas5UD9AOQ")

# Modo de operação: "polling" (local) ou "webhook" (produção)
MODE = os.getenv("MODE", "polling")

# URL pública para webhooks (necessário em produção)
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "")

# Banco de dados
DATABASE_PATH = os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "bitcoin_monitor.db"))

# Intervalo de verificação de preço (segundos)
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "60"))

# Porta do Flask
PORT = int(os.getenv("PORT", "5000"))

# CoinGecko API
COINGECKO_URL = "https://api.coingecko.com/api/v3"
