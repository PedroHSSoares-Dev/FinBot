import os
import schedule
import time
import requests
from datetime import datetime, timedelta
from pymongo import MongoClient
from dotenv import load_dotenv

# Carregar variáveis de ambiente
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

# Conectar ao MongoDB
client = MongoClient(os.getenv("MONGO_URI"))
db = client['finbot_db']
gastos_collection = db['gastos']
ganhos_collection = db['ganhos']
config_collection = db['configuracoes']

WAHA_API_URL = "http://localhost:3000/api/sendText"
GRUPO_PERMITIDO_ID = "120363420340746151@g.us"

def enviar_mensagem(texto):
    """Envia mensagem para o grupo do WhatsApp"""
    try:
        response = requests.post(
            WAHA_API_URL,
            json={
                "chatId": GRUPO_PERMITIDO_ID,
                "text": texto,
                "session": "default"
            },
            headers={
                "X-Api-Key": "123456",
                "Content-Type": "application/json"
            }
        )
        if response.status_code == 200:
            print(f"[SCHEDULER] Mensagem enviada: {texto[:50]}...")
        else:
            print(f"[SCHEDULER] Erro ao enviar: {response.status_code}")
    except Exception as e:
        print(f"[SCHEDULER] Falha ao enviar mensagem: {e}")

def processar_salario():
    """Verifica se hoje é dia de receber salário e adiciona automaticamente"""
    hoje = datetime.now()
    dia_hoje = hoje.day

    # Buscar configuração de salário
    config_salario = config_collection.find_one({"tipo": "salario"})

    if not config_salario:
        return

    dia_pagamento = config_salario.get("dia")
    valor = config_salario.get("valor")

    if dia_hoje == dia_pagamento:
        # Verificar se já foi adicionado hoje
        inicio_dia = hoje.replace(hour=0, minute=0, second=0, microsecond=0)
        ja_adicionado = ganhos_collection.find_one({
            "categoria": "Salário",
            "item": "Salário mensal (automático)",
            "created_at": {"$gte": inicio_dia}
        })

        if not ja_adicionado:
            # Adicionar salário na coleção de ganhos
            ganhos_collection.insert_one({
                "tipo": "entrada",
                "item": "Salário mensal (automático)",
                "valor": valor,
                "categoria": "Salário",
                "forma_pagamento": "N/A",
                "data": hoje.strftime("%Y-%m-%d"),
                "created_at": datetime.utcnow()
            })

            enviar_mensagem(f"💰 Salário recebido automaticamente: R$ {valor:.2f}")
            print(f"[SCHEDULER] Salário de R$ {valor:.2f} adicionado")

def calcular_fatura():
    """Calcula o valor atual da fatura do cartão de crédito"""
    config_fatura = config_collection.find_one({"tipo": "fatura"})

    if not config_fatura:
        return 0

    dia_fechamento = config_fatura.get("dia_fechamento")
    hoje = datetime.now()

    # Calcular período da fatura atual
    if hoje.day >= dia_fechamento:
        # Fatura do mês atual (fecha neste mês)
        data_fechamento_atual = hoje.replace(day=dia_fechamento, hour=23, minute=59, second=59)
        # Última fatura fechou mês passado
        mes_passado = hoje.replace(day=1) - timedelta(days=1)
        data_fechamento_anterior = mes_passado.replace(day=dia_fechamento, hour=23, minute=59, second=59)
    else:
        # Fatura do mês passado (ainda não fechou este mês)
        mes_passado = hoje.replace(day=1) - timedelta(days=1)
        data_fechamento_atual = mes_passado.replace(day=dia_fechamento, hour=23, minute=59, second=59)
        # Fatura anterior era 2 meses atrás
        dois_meses_atras = mes_passado.replace(day=1) - timedelta(days=1)
        data_fechamento_anterior = dois_meses_atras.replace(day=dia_fechamento, hour=23, minute=59, second=59)

    # Buscar todos os gastos no crédito entre o fechamento anterior e o atual
    gastos_credito = gastos_collection.find({
        "forma_pagamento": "Crédito",
        "created_at": {
            "$gt": data_fechamento_anterior,
            "$lte": data_fechamento_atual
        }
    })

    total_fatura = sum(g.get('valor', 0) for g in gastos_credito)
    return total_fatura

def verificar_alertas():
    """Verifica e envia alertas sobre a fatura"""
    config_fatura = config_collection.find_one({"tipo": "fatura"})

    if not config_fatura:
        return

    dia_debito = config_fatura.get("dia_debito")
    hoje = datetime.now()

    # Verificar se está próximo do débito (3 dias antes)
    if hoje.day == dia_debito - 3 or hoje.day == dia_debito - 1:
        total_fatura = calcular_fatura()

        # Calcular saldo disponível (entradas - saídas não crédito)
        inicio_mes = hoje.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        ganhos_mes = list(ganhos_collection.find({"created_at": {"$gte": inicio_mes}}))
        gastos_mes = list(gastos_collection.find({
            "created_at": {"$gte": inicio_mes},
            "forma_pagamento": {"$ne": "Crédito"}
        }))

        total_entrada = sum(g.get('valor', 0) for g in ganhos_mes)
        total_saida_nao_credito = sum(g.get('valor', 0) for g in gastos_mes)
        saldo_disponivel = total_entrada - total_saida_nao_credito

        # Alerta se fatura > saldo
        if total_fatura > saldo_disponivel:
            diferenca = total_fatura - saldo_disponivel
            msg = f"⚠️ ALERTA DE FATURA!\n\n"
            msg += f"Fatura atual: R$ {total_fatura:.2f}\n"
            msg += f"Saldo disponível: R$ {saldo_disponivel:.2f}\n"
            msg += f"Falta: R$ {diferenca:.2f}\n\n"
            msg += f"Débito em {dia_debito - hoje.day} dias (dia {dia_debito})"

            enviar_mensagem(msg)
            print(f"[SCHEDULER] Alerta de fatura enviado")

def job_diario():
    """Job que roda diariamente"""
    print(f"[SCHEDULER] Executando job diário às {datetime.now()}")
    processar_salario()
    verificar_alertas()

# Agendar jobs
schedule.every().day.at("08:00").do(job_diario)  # Roda todo dia às 8h da manhã

print("[SCHEDULER] Scheduler iniciado! Jobs agendados:")
print("  - Job diário: 08:00 (salário + alertas)")

# Loop principal
if __name__ == "__main__":
    while True:
        schedule.run_pending()
        time.sleep(60)  # Verifica a cada 1 minuto
