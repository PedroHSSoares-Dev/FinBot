import os
import requests
import json
import google.generativeai as genai
from fastapi import FastAPI, Request
from dotenv import load_dotenv
from pymongo import MongoClient
from datetime import datetime, timedelta

# --- CONFIGURAÇÕES ---
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

app = FastAPI()

genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
model = genai.GenerativeModel(
    model_name="gemini-2.5-flash",
    generation_config={"response_mime_type": "application/json"}
)

try:
    client = MongoClient(os.getenv("MONGO_URI"))
    db = client['finbot_db']
    gastos_collection = db['gastos']  # Apenas saídas
    ganhos_collection = db['ganhos']  # Apenas entradas
    config_collection = db['configuracoes']
    print("MongoDB Atlas: Conectado!")
except Exception as e:
    print(f"Erro Mongo: {e}")

WAHA_API_URL = "http://localhost:3000/api/sendText"

# SEU GRUPO
GRUPO_PERMITIDO_ID = "120363420340746151@g.us"

SYSTEM_PROMPT = """
ATUE COMO: Um assistente financeiro pessoal e inteligente (FinBot).
DATA DE HOJE: {data_atual}

SEU OBJETIVO: Analisar a mensagem do usuário e gerar UM JSON estruturado para execução de código. Não responda com texto conversacional, APENAS JSON.

--- REGRAS DE CLASSIFICAÇÃO ---

1. AÇÃO: "salvar" (Para registrar novos gastos ou ganhos)
   - TIPO "saida": Palavras como "gastei", "comprei", "paguei", "uber", "ifood", "restaurante".
   - TIPO "entrada": Palavras como "recebi", "ganhei", "salário", "pix", "vendido".

   - CATEGORIAS SAÍDA:
     * Essenciais: [Mercado, Conta de luz/água/internet, Aluguel, Condomínio]
     * Alimentação: [Restaurante, iFood, Delivery, Lanche, Bar, Café]
     * Transporte: [Uber, Combustível, Estacionamento, Ônibus, Metrô]
     * Casa: [Móveis, Decoração, Utensílios, Reforma]
     * Lazer: [Cinema, Show, Viagem, Streaming, Games]
     * Saúde: [Farmácia, Médico, Plano de saúde, Academia]
     * Educação: [Curso, Livro, Material escolar]
     * Compras: [Roupa, Eletrônico, Presente para outros]
     * Outros: [Qualquer coisa que não se encaixe]

   - CATEGORIAS ENTRADA: [Salário, Freelance, Investimento, Presente, Outros]

   - FORMA DE PAGAMENTO (OBRIGATÓRIO para saídas):
     * Pix, Crédito, Débito, Dinheiro
     * Identifique palavras como "no pix", "no crédito", "no débito", "em dinheiro"
     * Se não especificado para saída, assuma "Pix"
     * Para entradas, sempre use "N/A"

   - DATA (MUITO IMPORTANTE - Analise cuidadosamente):
     * "hoje" ou sem mencionar data → data de hoje ({data_atual})
     * "ontem" → 1 dia antes de hoje
     * "anteontem" → 2 dias antes de hoje
     * "semana passada", "na semana passada" → aproximadamente 7 dias atrás
     * "mês passado", "no mês passado" → aproximadamente 30 dias atrás
     * "dia X" (ex: "dia 15", "no dia 20") → dia X do mês atual se ainda não passou, senão do mês passado
     * "X dias atrás" (ex: "3 dias atrás") → subtrair X dias de hoje
     * SEMPRE retorne no formato "YYYY-MM-DD"

2. AÇÃO: "consultar" (Para saber status financeiro - RESUMO GERAL)
   - PERIODO: "hoje", "ontem", "semana" (últimos 7 dias), "mes" (este mês), "total" (tudo).
   - O que procurar: "quanto gastei?", "resumo do mês", "meu saldo", "total da semana".
   - Retorna resumo completo com categorias, formas de pagamento e insights.

2B. AÇÃO: "consultar_especifica" (Para perguntas ESPECÍFICAS sobre dados)
   - Use quando o usuário faz perguntas diretas sobre:
     * "Quanto gastei com X?" (categoria específica)
     * "Quanto foi no crédito?" (forma de pagamento específica)
     * "Qual foi meu maior gasto?"
     * "Onde gastei mais?"
     * "Quanto recebi de X?"
     * "Qual minha fatura atual?"
     * "Tenho saldo para comprar X?"
   - TIPO: "categoria", "forma_pagamento", "maior_gasto", "fatura", "saldo_para"
   - PERIODO: igual ao consultar normal
   - FILTRO: nome da categoria ou forma de pagamento (se aplicável)

2B. AÇÃO: "consultar_especifica" (Para perguntas ESPECÍFICAS sobre dados)
   - Use quando o usuário faz perguntas diretas sobre:
     * "Quanto gastei com X?" (categoria específica)
     * "Quanto foi no crédito?" (forma de pagamento específica)
     * "Qual foi meu maior gasto?"
     * "Onde gastei mais?"
     * "Quanto recebi de X?"
     * "Qual minha fatura atual?"
     * "Tenho saldo para comprar X?"
   - TIPO: "categoria", "forma_pagamento", "maior_gasto", "fatura", "saldo_para"
   - PERIODO: igual ao consultar normal
   - FILTRO: nome da categoria ou forma de pagamento (se aplicável)

3. AÇÃO: "apagar" (Correção de erro)
   - O que procurar: "apaga", "apague", "desfaz", "digitei errado", "excluir", "deleta".
   - ALVO: "ultimo" (último registro), "hoje" (todos de hoje), "tudo" (todos os registros).

4. AÇÃO: "configurar_salario" (Configurar recebimento mensal automático)
   - O que procurar: "dia do pagamento", "recebo salário dia", "meu salário é"
   - Capturar: dia do mês (1-31) e valor

5. AÇÃO: "configurar_fatura" (Configurar cartão de crédito)
   - O que procurar: "fatura fecha dia", "débito automático dia"
   - Capturar: dia_fechamento e dia_debito

6. AÇÃO: "ignorar" (Conversa fiada)
   - O que procurar: "bom dia", "oi", "tudo bem", memes, stickers.

--- FORMATO DE RESPOSTA (JSON) ---

CASO 1 (SALVAR - UM ÚNICO LANÇAMENTO):
{{
  "acao": "salvar",
  "tipo": "entrada" | "saida",
  "item": "Descrição curta",
  "valor": 0.00 (float positivo),
  "categoria": "Categoria Escolhida",
  "forma_pagamento": "Pix" | "Crédito" | "Débito" | "Dinheiro" | "N/A",
  "data": "YYYY-MM-DD"  // Calcule a data correta baseado nas regras acima!
}}

EXEMPLOS DE DATA:
- "Gastei 50 ontem" → se hoje é 2025-01-26, data deve ser "2025-01-25"
- "Comprei no dia 15" → se hoje é 2025-01-26, data deve ser "2025-01-15"
- "Paguei 3 dias atrás" → se hoje é 2025-01-26, data deve ser "2025-01-23"

CASO 1B (SALVAR - MÚLTIPLOS LANÇAMENTOS):
Se a mensagem tiver múltiplos gastos/ganhos, retorne:
{{
  "acao": "multiplo",
  "lancamentos": [
    {{
      "tipo": "entrada" | "saida",
      "item": "Descrição",
      "valor": 0.00,
      "categoria": "Categoria",
      "forma_pagamento": "Pix" | "Crédito" | "Débito" | "Dinheiro" | "N/A",
      "data": "YYYY-MM-DD"
    }},
    // ... mais lançamentos
  "alvo": "ultimo" | "hoje" | "tudo"
}}

CASO 4 (IGNORAR):
{{
  "acao": "ignorar"
}}

CASO 5 (CONFIGURAR SALÁRIO):
{{
  "acao": "configurar_salario",
  "dia": 1-31 (int),
  "valor": 0.00 (float)
}}

CASO 6 (CONFIGURAR FATURA):
{{
  "acao": "configurar_fatura",
  "dia_fechamento": 1-31 (int),
  "dia_debito": 1-31 (int)
}}

CASO 7 (MÚLTIPLAS AÇÕES - Configurações + Lançamentos):
Se a mensagem contiver TANTO configurações (salário/fatura) QUANTO lançamentos, retorne:
{{
  "acao": "multiplo_com_config",
  "configuracoes": {{
    "salario": {{"dia": X, "valor": Y}} (opcional, se mencionado),
    "fatura": {{"dia_fechamento": X, "dia_debito": Y}} (opcional, se mencionado)
  }},
  "lancamentos": [
    {{
      "tipo": "entrada" | "saida",
      "item": "Descrição",
      "valor": 0.00,
      "categoria": "Categoria",
      "forma_pagamento": "Pix" | "Crédito" | "Débito" | "Dinheiro" | "N/A",
      "data": "YYYY-MM-DD"
    }},
    // ... mais lançamentos
  ]
}}

IMPORTANTE: Use "multiplo_com_config" sempre que houver menção a salário/fatura junto com gastos/ganhos!
"""

@app.get("/webhook-test")
async def test_webhook():
    return {"status": "webhook endpoint is working"}

@app.post("/webhook")
async def receive_webhook(request: Request):
    try:
        data = await request.json()
        payload = data.get('payload', {})

        # Dados brutos
        message_text = payload.get('body')
        raw_from = payload.get('from')
        raw_to = payload.get('to')
        from_me = payload.get('fromMe')

        # --- CORREÇÃO DE LÓGICA DE GRUPO ---
        # Se fui eu que mandei, o ID do grupo está no 'to'.
        # Se foi outra pessoa, o ID do grupo está no 'from'.
        if from_me:
            chat_id_real = raw_to
        else:
            chat_id_real = raw_from

        # --- FILTRO 1: É O GRUPO CERTO? (SILENCIOSO) ---
        # Ignora tudo que não for do grupo sem logar
        if chat_id_real != GRUPO_PERMITIDO_ID:
            return {"status": "ignored_chat"}

        # A partir daqui, só loga eventos do grupo
        print(f"\n[GRUPO] Mensagem: {message_text if message_text else 'vazia'}")

        # --- FILTRO 2: É LOOP DO BOT? ---
        # Ignora as respostas de confirmação do bot
        if message_text and (message_text.startswith("✅") or message_text.startswith("❌") or
                            message_text.startswith("💸") or message_text.startswith("💰") or
                            message_text.startswith("📊") or message_text.startswith("🗑️")):
            return {"status": "ignored_bot_reply"}

        if not message_text:
            return {"status": "empty"}

    except Exception as e:
        print(f"Erro Payload: {e}")
        return {"status": "error"}

    # --- PROCESSAMENTO IA ---
    try:
        prompt = SYSTEM_PROMPT.format(data_atual=datetime.now().strftime("%Y-%m-%d"))
        response = model.generate_content(prompt + f"\n\nUSER: {message_text}")
        resultado = json.loads(response.text)
        print(f"[IA] Acao: {resultado.get('acao')}")
    except:
        return {"status": "error_ai"}

    # --- AÇÃO ---
    msg = None

    if resultado.get("acao") == "salvar":
        resultado['created_at'] = datetime.utcnow()

        # Salvar em coleções separadas
        if resultado.get('tipo') == 'entrada':
            ganhos_collection.insert_one(resultado)
        else:
            gastos_collection.insert_one(resultado)

        tipo_emoji = "💰" if resultado.get('tipo') == 'entrada' else "💸"
        msg = f"{tipo_emoji} R$ {resultado['valor']} em {resultado['categoria']} ({resultado['item']})"

    elif resultado.get("acao") == "multiplo":
        lancamentos = resultado.get("lancamentos", [])
        salvos = []
        total_entradas = 0
        total_saidas = 0

        for lanc in lancamentos:
            lanc['created_at'] = datetime.utcnow()

            # Salvar em coleções separadas
            if lanc.get('tipo') == 'entrada':
                ganhos_collection.insert_one(lanc)
            else:
                gastos_collection.insert_one(lanc)

            tipo_emoji = "💰" if lanc.get('tipo') == 'entrada' else "💸"
            valor = lanc.get('valor', 0)

            if lanc.get('tipo') == 'entrada':
                total_entradas += valor
            else:
                total_saidas += valor

            salvos.append(f"{tipo_emoji} {lanc.get('item')}: R$ {valor:.2f}")

        saldo_batch = total_entradas - total_saidas
        msg = f"✅ Salvei {len(salvos)} lançamentos:\n\n" + "\n".join(salvos)
        msg += f"\n\n📊 Resumo do lote:\n💰 Entradas: R$ {total_entradas:.2f}\n💸 Saídas: R$ {total_saidas:.2f}\n{'🟢' if saldo_batch >= 0 else '🔴'} Saldo: R$ {saldo_batch:.2f}"

    elif resultado.get("acao") == "multiplo_com_config":
        msgs = []

        # Processar configurações primeiro
        configs = resultado.get("configuracoes", {})

        # Salário
        if "salario" in configs and configs["salario"]:
            sal = configs["salario"]
            config_collection.update_one(
                {"tipo": "salario"},
                {"$set": {"dia": sal.get("dia"), "valor": sal.get("valor"), "updated_at": datetime.utcnow()}},
                upsert=True
            )
            msgs.append(f"✅ Salário configurado: R$ {sal.get('valor'):.2f} todo dia {sal.get('dia')}")

        # Fatura
        if "fatura" in configs and configs["fatura"]:
            fat = configs["fatura"]
            config_collection.update_one(
                {"tipo": "fatura"},
                {"$set": {
                    "dia_fechamento": fat.get("dia_fechamento"),
                    "dia_debito": fat.get("dia_debito"),
                    "updated_at": datetime.utcnow()
                }},
                upsert=True
            )
            msgs.append(f"✅ Cartão configurado: Fecha dia {fat.get('dia_fechamento')}, débito dia {fat.get('dia_debito')}")

        # Processar lançamentos
        lancamentos = resultado.get("lancamentos", [])
        salvos = []
        total_entradas = 0
        total_saidas = 0

        for lanc in lancamentos:
            lanc['created_at'] = datetime.utcnow()

            # Salvar em coleções separadas
            if lanc.get('tipo') == 'entrada':
                ganhos_collection.insert_one(lanc)
            else:
                gastos_collection.insert_one(lanc)

            tipo_emoji = "💰" if lanc.get('tipo') == 'entrada' else "💸"
            valor = lanc.get('valor', 0)

            if lanc.get('tipo') == 'entrada':
                total_entradas += valor
            else:
                total_saidas += valor

            salvos.append(f"{tipo_emoji} {lanc.get('item')}: R$ {valor:.2f}")

        if salvos:
            saldo_batch = total_entradas - total_saidas
            msgs.append(f"✅ Salvei {len(salvos)} lançamentos:\n\n" + "\n".join(salvos))
            msgs.append(f"\n📊 Resumo do lote:\n💰 Entradas: R$ {total_entradas:.2f}\n💸 Saídas: R$ {total_saidas:.2f}\n{'🟢' if saldo_batch >= 0 else '🔴'} Saldo: R$ {saldo_batch:.2f}")

        msg = "\n\n".join(msgs)

    elif resultado.get("acao") == "consultar":
        periodo = resultado.get("periodo", "total")

        # Calcular data de início baseado no período
        hoje = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        if periodo == "hoje":
            data_inicio = hoje
        elif periodo == "ontem":
            data_inicio = hoje - timedelta(days=1)
            data_fim = hoje
        elif periodo == "semana":
            data_inicio = hoje - timedelta(days=7)
        elif periodo == "mes":
            data_inicio = hoje.replace(day=1)
        else:  # total
            data_inicio = datetime(2020, 1, 1)

        # Consultar dados das duas coleções
        filtro = {"created_at": {"$gte": data_inicio}}
        if periodo == "ontem":
            filtro["created_at"]["$lt"] = data_fim

        ganhos = list(ganhos_collection.find(filtro))
        gastos = list(gastos_collection.find(filtro))

        # Calcular totais
        total_entrada = sum(g.get('valor', 0) for g in ganhos)
        total_saida = sum(g.get('valor', 0) for g in gastos)
        saldo = total_entrada - total_saida

        # Análise por categoria
        categorias_saida = {}
        categorias_entrada = {}
        formas_pagamento = {}

        # Processar gastos
        for g in gastos:
            cat = g.get('categoria', 'Outros')
            valor = g.get('valor', 0)
            categorias_saida[cat] = categorias_saida.get(cat, 0) + valor

            # Análise por forma de pagamento (apenas saídas)
            forma = g.get('forma_pagamento', 'Não especificado')
            formas_pagamento[forma] = formas_pagamento.get(forma, 0) + valor

        # Processar ganhos
        for g in ganhos:
            cat = g.get('categoria', 'Outros')
            valor = g.get('valor', 0)
            categorias_entrada[cat] = categorias_entrada.get(cat, 0) + valor

        periodo_texto = {
            "hoje": "Hoje",
            "ontem": "Ontem",
            "semana": "Últimos 7 dias",
            "mes": "Este mês",
            "total": "Total geral"
        }.get(periodo, "Período")

        # Montar mensagem básica
        msg = f"📊 *{periodo_texto}*\n\n"
        msg += f"💰 Entradas: R$ {total_entrada:.2f}\n"
        msg += f"💸 Saídas: R$ {total_saida:.2f}\n"
        msg += f"{'🟢' if saldo >= 0 else '🔴'} Saldo: R$ {saldo:.2f}\n"

        # Adicionar breakdown por categoria (saídas)
        if categorias_saida:
            msg += f"\n*📉 Gastos por categoria:*\n"
            for cat, valor in sorted(categorias_saida.items(), key=lambda x: x[1], reverse=True):
                percentual = (valor / total_saida * 100) if total_saida > 0 else 0
                msg += f"  • {cat}: R$ {valor:.2f} ({percentual:.1f}%)\n"

        # Adicionar breakdown por categoria (entradas)
        if categorias_entrada:
            msg += f"\n*📈 Ganhos por categoria:*\n"
            for cat, valor in sorted(categorias_entrada.items(), key=lambda x: x[1], reverse=True):
                percentual = (valor / total_entrada * 100) if total_entrada > 0 else 0
                msg += f"  • {cat}: R$ {valor:.2f} ({percentual:.1f}%)\n"

        # Adicionar breakdown por forma de pagamento
        if formas_pagamento:
            msg += f"\n*💳 Gastos por forma de pagamento:*\n"
            for forma, valor in sorted(formas_pagamento.items(), key=lambda x: x[1], reverse=True):
                percentual = (valor / total_saida * 100) if total_saida > 0 else 0
                emoji_forma = {"Pix": "📱", "Crédito": "💳", "Débito": "🏦", "Dinheiro": "💵"}.get(forma, "❓")
                msg += f"  {emoji_forma} {forma}: R$ {valor:.2f} ({percentual:.1f}%)\n"

        # Gerar insights e feedbacks práticos com IA
        if gastos or ganhos:
            try:
                # Calcular médias e estatísticas
                valor_medio_pedido = categorias_saida.get('Alimentação', 0) / max(
                    len([g for g in gastos if g.get('categoria') == 'Alimentação']), 1
                )

                insight_prompt = f"""
Você é um secretário financeiro pessoal. Analise este resumo e dê feedbacks PRÁTICOS e ACIONÁVEIS como um coach financeiro.

Período: {periodo_texto}
Entradas: R$ {total_entrada:.2f}
Saídas: R$ {total_saida:.2f}
Saldo: R$ {saldo:.2f}
Gastos por categoria: {categorias_saida}
Ganhos por categoria: {categorias_entrada}

REGRAS IMPORTANTES:
1. Se "Alimentação" > R$ 200: Calcule quantas refeições poderiam ser feitas em casa e a economia. Ex: "Se você tivesse cozinhado 5 vezes, economizaria uns R$ 150"
2. Se "Transporte" alto: Sugira alternativas práticas. Ex: "Já pensou em usar metrô? Economizaria R$ X por semana"
3. Se "Lazer" > 15% do total: Alerte de forma amigável mas direta
4. Se saldo positivo > 20%: Parabenize e sugira investimento
5. Se saldo negativo: Dê alerta urgente e dica específica de corte

IMPORTANTE:
- Seja direto, informal e amigável (como um amigo dando conselho)
- SEMPRE calcule valores específicos nas sugestões
- Use exemplos práticos do dia a dia
- Máximo 3-4 linhas
- Não use emojis (eles já estão na mensagem)

Responda APENAS com os insights, sem introdução.
"""
                insight_response = model.generate_content(insight_prompt)
                insights = insight_response.text.strip()

                if insights:
                    msg += f"\n\n💬 *Seu secretário financeiro diz:*\n{insights}"
            except Exception as e:
                print(f"Erro ao gerar insights: {e}")

    elif resultado.get("acao") == "apagar":
        alvo = resultado.get("alvo", "ultimo")

        if alvo == "ultimo":
            # Buscar o último registro (verifica gastos e ganhos)
            ultimo_gasto = gastos_collection.find_one(sort=[("created_at", -1)])
            ultimo_ganho = ganhos_collection.find_one(sort=[("created_at", -1)])

            # Determinar qual é mais recente
            ultimo = None
            collection_to_delete = None

            if ultimo_gasto and ultimo_ganho:
                if ultimo_gasto.get('created_at') > ultimo_ganho.get('created_at'):
                    ultimo = ultimo_gasto
                    collection_to_delete = gastos_collection
                else:
                    ultimo = ultimo_ganho
                    collection_to_delete = ganhos_collection
            elif ultimo_gasto:
                ultimo = ultimo_gasto
                collection_to_delete = gastos_collection
            elif ultimo_ganho:
                ultimo = ultimo_ganho
                collection_to_delete = ganhos_collection

            if ultimo:
                collection_to_delete.delete_one({"_id": ultimo["_id"]})
                msg = f"🗑️ Último registro apagado: R$ {ultimo.get('valor', 0):.2f} em {ultimo.get('categoria', 'N/A')}"
            else:
                msg = "❌ Nenhum registro encontrado para apagar"

        elif alvo == "hoje":
            # Apagar todos os registros de hoje
            hoje = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            result_gastos = gastos_collection.delete_many({"created_at": {"$gte": hoje}})
            result_ganhos = ganhos_collection.delete_many({"created_at": {"$gte": hoje}})
            total = result_gastos.deleted_count + result_ganhos.deleted_count
            msg = f"🗑️ {total} registro(s) de hoje foram apagados"

        elif alvo == "tudo":
            # Apagar TODOS os registros
            result_gastos = gastos_collection.delete_many({})
            result_ganhos = ganhos_collection.delete_many({})
            total = result_gastos.deleted_count + result_ganhos.deleted_count
            msg = f"🗑️ Todos os {total} registros foram apagados"

    elif resultado.get("acao") == "configurar_salario":
        dia = resultado.get("dia")
        valor = resultado.get("valor")

        # Salvar ou atualizar configuração de salário
        config_collection.update_one(
            {"tipo": "salario"},
            {"$set": {"dia": dia, "valor": valor, "updated_at": datetime.utcnow()}},
            upsert=True
        )
        msg = f"✅ Salário configurado: R$ {valor:.2f} todo dia {dia} do mês"

    elif resultado.get("acao") == "configurar_fatura":
        dia_fechamento = resultado.get("dia_fechamento")
        dia_debito = resultado.get("dia_debito")

        # Salvar ou atualizar configuração de fatura
        config_collection.update_one(
            {"tipo": "fatura"},
            {"$set": {
                "dia_fechamento": dia_fechamento,
                "dia_debito": dia_debito,
                "updated_at": datetime.utcnow()
            }},
            upsert=True
        )
        msg = f"✅ Cartão configurado: Fecha dia {dia_fechamento}, débito dia {dia_debito}"

    elif resultado.get("acao") == "consultar_especifica":
        tipo = resultado.get("tipo")
        periodo = resultado.get("periodo", "mes")
        filtro_nome = resultado.get("filtro")
        
        # Calcular datas (reutilizando lógica)
        hoje = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        if periodo == "hoje":
            data_inicio = hoje
        elif periodo == "ontem":
            data_inicio = hoje - timedelta(days=1)
            data_fim = hoje
        elif periodo == "semana":
            data_inicio = hoje - timedelta(days=7)
        elif periodo == "mes":
            data_inicio = hoje.replace(day=1)
        else:
            data_inicio = datetime(2020, 1, 1)

        query = {"created_at": {"$gte": data_inicio}}
        if periodo == "ontem":
            query["created_at"]["$lt"] = data_fim

        if tipo == "categoria":
            # Filtro por categoria (case insensitive regex)
            if filtro_nome:
                query["categoria"] = {"$regex": filtro_nome, "$options": "i"}
            
            gastos = list(gastos_collection.find(query))
            total = sum(g.get('valor', 0) for g in gastos)
            
            msg = f"📊 *Gastos com '{filtro_nome or 'Tudo'}' ({periodo})*\n"
            msg += f"💸 Total: R$ {total:.2f}\n"
            if gastos:
                msg += f"📝 {len(gastos)} lançamentos encontrados."

        elif tipo == "forma_pagamento":
            if filtro_nome:
                query["forma_pagamento"] = {"$regex": filtro_nome, "$options": "i"}
            
            gastos = list(gastos_collection.find(query))
            total = sum(g.get('valor', 0) for g in gastos)
            
            msg = f"💳 *Gastos no '{filtro_nome or 'Geral'}' ({periodo})*\n"
            msg += f"💸 Total: R$ {total:.2f}\n"

        elif tipo == "maior_gasto":
            maior = gastos_collection.find_one(query, sort=[("valor", -1)])
            if maior:
                msg = f"❗ *Maior gasto ({periodo})*\n"
                msg += f"💸 R$ {maior.get('valor'):.2f} em {maior.get('categoria')}\n"
                msg += f"📝 Item: {maior.get('item')}\n"
                msg += f"📅 Data: {maior.get('data')}"
            else:
                msg = f"✅ Nenhum gasto encontrado neste período."

        elif tipo == "fatura":
            # Buscar configuração da fatura
            config_fatura = config_collection.find_one({"tipo": "fatura"})
            if not config_fatura:
                msg = "⚠️ Fatura não configurada. Diga 'Minha fatura fecha dia X e vence dia Y'."
            else:
                dia_fechamento = config_fatura.get("dia_fechamento")
                hoje_dia = datetime.now().day
                
                # Definir intervalo da fatura atual
                # Se hoje < dia_fechamento, fatura atual começou mês passado no dia_fechamento
                # Se hoje >= dia_fechamento, fatura atual começou neste mês no dia_fechamento
                data_atual = datetime.now()
                if hoje_dia < dia_fechamento:
                    mes_inicio = data_atual.month - 1
                    ano_inicio = data_atual.year
                    if mes_inicio == 0:
                        mes_inicio = 12
                        ano_inicio -= 1
                    inicio_fatura = data_atual.replace(year=ano_inicio, month=mes_inicio, day=dia_fechamento, hour=0, minute=0, second=0)
                else:
                    inicio_fatura = data_atual.replace(day=dia_fechamento, hour=0, minute=0, second=0)
                
                # Buscar gastos no Crédito desde o fechamento
                gastos_credito = list(gastos_collection.find({
                    "forma_pagamento": "Crédito",
                    "created_at": {"$gte": inicio_fatura}
                }))
                
                total_fatura = sum(g.get('valor', 0) for g in gastos_credito)
                msg = f"💳 *Fatura Atual*\n"
                msg += f"📅 Desde: {inicio_fatura.strftime('%d/%m')}\n"
                msg += f"💸 Total parcial: R$ {total_fatura:.2f}\n"
                msg += f"📝 {len(gastos_credito)} compras no crédito"

        elif tipo == "saldo_para":
            valor_alvo = resultado.get("valor_alvo", 0)
            
            # Calcular saldo total atual (independente do periodo solicitado, saldo é sempre total)
            total_ganhos = sum(g.get('valor', 0) for g in ganhos_collection.find())
            total_gastos = sum(g.get('valor', 0) for g in gastos_collection.find())
            saldo_atual = total_ganhos - total_gastos
            
            msg = f"💰 *Análise de Saldo*\n"
            msg += f"💵 Saldo disponível: R$ {saldo_atual:.2f}\n"
            
            if valor_alvo > 0:
                if saldo_atual >= valor_alvo:
                    msg += f"✅ Sim! Você tem saldo para gastar R$ {valor_alvo:.2f}."
                else:
                    falta = valor_alvo - saldo_atual
                    msg += f"❌ Não. Faltam R$ {falta:.2f} para essa compra."

    # Enviar mensagem se houver
    if msg:
        try:
            response = requests.post(
                WAHA_API_URL,
                json={
                    "chatId": chat_id_real,
                    "text": msg,
                    "session": "default"
                },
                headers={
                    "X-Api-Key": "123456",
                    "Content-Type": "application/json"
                }
            )
            if response.status_code == 200:
                print(f"[OK] Mensagem enviada")
            else:
                print(f"[ERRO] WAHA retornou: {response.status_code}")
        except Exception as e:
            print(f"[ERRO] Falha ao enviar: {e}")

    return {"status": "processed"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)