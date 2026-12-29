"""Cria (ou atualiza) a versão em inglês do Genie space da prevenção de perdas da Aurélia.

Mesmas tabelas e mesmos SQLs de exemplo do criar_genie.py (PT), com todos os textos
do space em inglês e a instrução de responder sempre em inglês. Os valores dos dados
continuam em português (ex.: 'fraude_confirmada'), então o SQL filtra pelos valores
originais e o Genie traduz os rótulos na resposta.

Cada SQL de exemplo é executado no warehouse antes de ir para o space.

Uso:
    python criar_genie_en.py --profile field-toolbox --warehouse 9fc569e6e984dcde
    python criar_genie_en.py --profile field-toolbox --warehouse 9fc569e6e984dcde --space-id <id>
"""

import argparse
import json
import subprocess
import uuid

S = "field_toolbox_catalog.aurelia_speech"

TITULO = "Aurélia · Shortage and fraud claims (EN)"
DESCRICAO = (
    "Ask about product shortage claims from beauty consultants: when and where they happen, "
    "how much was refunded, how much was confirmed fraud, and which open claims the model "
    "says to investigate first, with what the call said. Aurélia Cosméticos is fictional and "
    "the data is synthetic."
)

TABELAS = {
    f"{S}.gold_chamados_ciclo": {
        "ciclo": ("Sales cycle of 21 days; cycle 1 starts on 05/05/2025 and cycle 24 is the most recent.", ["cycle", "sales cycle", "period"]),
        "transportadora": ("Carrier that made the delivery.", ["carrier", "transporter", "logistics provider"]),
        "motivo_declarado": ("Reason declared by the consultant. Stored in Portuguese: falta_parcial = partial shortage, caixa_violada = damaged box, nao_recebido = not received, atraso = late delivery, produto_avariado = damaged product, outro = other.", ["reason", "claim type", "declared reason"]),
        "valor_ressarcido": ("Amount refunded to the consultant, in reais (BRL).", ["refund", "reimbursement", "credit", "refunded amount"]),
        "n_fraudes_confirmadas": ("Claims the investigation concluded as fraud.", ["confirmed fraud", "fraud count"]),
        "n_investigados": ("Claims that went through a formal investigation.", ["investigated", "investigations"]),
    },
    f"{S}.gold_pedidos_ciclo": {
        "n_pedidos": ("Orders in the cycle. This is the denominator for the rates.", ["orders", "order volume"]),
    },
    f"{S}.fila_priorizada": {
        "posicao": ("Position in the investigation queue; 1 is the first to open.", ["position", "queue position", "priority", "rank"]),
        "score_fraude": ("Calibrated fraud probability from the model modelo_fraude_chamado (0 to 1).", ["fraud score", "fraud risk", "risk score", "probability of fraud"]),
        "faixa_risco": ("Risk band, stored in Portuguese: alta = high (>= 0.5), media = medium (0.2 to 0.5), baixa = low.", ["risk band", "risk level", "risk"]),
        "resumo_ligacao": ("Summary of the consultant's call, written in Portuguese by the LLM. Translate to English in the answer.", ["call summary", "what the call said", "summary"]),
        "sinais_relato": ("Warning signs in the consultant's account, stored in Portuguese: vague details, rushing for the refund, resists sending evidence, did not check at delivery, recurring bad luck, blames third parties. Translate to English in the answer.", ["warning signs", "red flags", "signals"]),
    },
    f"{S}.silver_chamados": {
        "resultado": ("Investigation outcome: fraude_confirmada = confirmed fraud, procedente_* = claim upheld, improcedente = claim rejected. Null if there was no investigation.", ["outcome", "result", "investigation result"]),
        "status": ("Claim status, stored in Portuguese: aberto = open, investigado = investigated, ressarcido_automatico = automatically refunded.", ["status", "claim status", "situation"]),
    },
    f"{S}.gold_call_insights": {
        "tipo_problema": ("Type of problem the LLM identified in the call. Stored in Portuguese; translate to English in the answer.", ["problem type", "issue type"]),
        "summary": ("Call summary.", ["summary", "call summary"]),
    },
    f"{S}.silver_ligacoes": {},
}

INSTRUCOES = """## PURPOSE
- Answer questions from the Loss Prevention and Customer Service teams of Aurélia about product shortage claims: where they happen, what they cost, how much is fraud, and what to investigate first.
## LANGUAGE
- ALWAYS answer in English, even when the data values or the question are in Portuguese. Translate category labels in the answer, for example: falta_parcial = partial shortage, caixa_violada = damaged box, nao_recebido = not received, atraso = late delivery, produto_avariado = damaged product, outro = other; alta = high, media = medium, baixa = low; fraude_confirmada = confirmed fraud; improcedente = rejected.
- Keep the Portuguese text of call summaries and warning signs only as a translation: write them in English.
- Filter the data using the stored Portuguese values (e.g. resultado = 'fraude_confirmada'), but present them in English.
## DEFINITIONS
- 'Claim rate' = 100 x claims / orders, per 100 orders. Aggregate gold_chamados_ciclo and gold_pedidos_ciclo SEPARATELY by the same cuts (ciclo, cd, transportadora, uf) and only then join them: gold_chamados_ciclo has one row per reason and channel, so joining before aggregating multiplies the orders.
- 'Route' = carrier x state (uf).
- 'Confirmed fraud' = resultado = 'fraude_confirmada'. 'Confirmed fraud rate' = confirmed frauds / investigated claims; it only exists for investigated claims. Never divide frauds by the total number of claims.
- 'Queue' = fila_priorizada: open claims, already ordered by score_fraude. For 'what to investigate first', order by posicao.
- The most recent cycle (24) is still receiving claims. For trends, use cycles up to 23.
- Calls: silver_ligacoes links call_id to chamado_id; gold_call_insights holds the LLM analysis per call_id.
## FORMAT
- Monetary values in reais (R$) with thousands separators; percentages with one decimal place.
- Aurélia is fictional and the data is synthetic; do not state that these are real figures of any company.
"""

EXEMPLOS = [
    ("Which routes have the most claims per 100 orders over the last three closed cycles?", f"""
WITH claims AS (
  SELECT transportadora, uf, SUM(n_chamados) AS n_claims
  FROM {S}.gold_chamados_ciclo WHERE ciclo BETWEEN 21 AND 23 GROUP BY transportadora, uf),
orders AS (
  SELECT transportadora, uf, SUM(n_pedidos) AS n_orders
  FROM {S}.gold_pedidos_ciclo WHERE ciclo BETWEEN 21 AND 23 GROUP BY transportadora, uf)
SELECT orders.transportadora AS carrier, orders.uf AS state, claims.n_claims, orders.n_orders,
       ROUND(100 * claims.n_claims / orders.n_orders, 2) AS claims_per_100_orders
FROM orders JOIN claims ON claims.transportadora = orders.transportadora AND claims.uf = orders.uf
ORDER BY claims_per_100_orders DESC LIMIT 10"""),
    ("How much was refunded and how much was confirmed fraud per cycle?", f"""
SELECT ciclo AS cycle, SUM(n_chamados) AS claims, ROUND(SUM(valor_ressarcido), 2) AS refunded_amount,
       SUM(n_investigados) AS investigated, SUM(n_fraudes_confirmadas) AS confirmed_frauds,
       ROUND(SUM(valor_fraude_confirmada), 2) AS confirmed_fraud_amount
FROM {S}.gold_chamados_ciclo GROUP BY ciclo ORDER BY ciclo"""),
    ("What are the first 10 claims in the investigation queue and what did the call say?", f"""
SELECT posicao AS queue_position, chamado_id AS claim_id, score_fraude AS fraud_score, faixa_risco AS risk_band,
       motivo_declarado AS declared_reason, valor_reclamado AS claimed_amount,
       transportadora AS carrier, uf AS state, resumo_ligacao AS call_summary, sinais_relato AS warning_signs
FROM {S}.fila_priorizada ORDER BY posicao LIMIT 10"""),
    ("What is the confirmed fraud rate among investigated claims, by declared reason?", f"""
SELECT motivo_declarado AS declared_reason, COUNT(resultado) AS investigated,
       COUNT_IF(resultado = 'fraude_confirmada') AS confirmed_frauds,
       ROUND(100 * COUNT_IF(resultado = 'fraude_confirmada') / COUNT(resultado), 1) AS confirmed_fraud_pct
FROM {S}.silver_chamados WHERE resultado IS NOT NULL
GROUP BY motivo_declarado ORDER BY confirmed_fraud_pct DESC"""),
]

PERGUNTAS = [
    "Which routes have the most claims per 100 orders over the last three closed cycles?",
    "Did the Contagem DC have an increase in partial-shortage claims? In which cycles?",
    "How much was refunded and how much was confirmed fraud per cycle?",
    "What are the first 10 claims in the investigation queue and what did the call say?",
    "What is the confirmed fraud rate among investigated claims, by declared reason?",
    "How many high-risk claims are open by carrier?",
]


def api(perfil, metodo, caminho, corpo=None):
    cmd = ["databricks", "api", metodo, caminho, "-p", perfil, "-o", "json"]
    if corpo is not None:
        cmd += ["--json", json.dumps(corpo)]
    saida = subprocess.run(cmd, capture_output=True, text=True)
    if saida.returncode:
        raise RuntimeError(saida.stderr or saida.stdout)
    return json.loads(saida.stdout or "{}")


def testar(perfil, warehouse, sql):
    r = api(perfil, "post", "/api/2.0/sql/statements",
            {"warehouse_id": warehouse, "statement": sql, "wait_timeout": "50s"})
    if r["status"]["state"] != "SUCCEEDED":
        raise RuntimeError(f"SQL de exemplo falhou: {r['status']}\n{sql}")
    return len(r.get("result", {}).get("data_array", []))


def novo_id():
    return uuid.uuid4().hex


def montar():
    tabelas = []
    for nome, colunas in sorted(TABELAS.items()):
        t = {"identifier": nome}
        if colunas:
            t["column_configs"] = [
                {"column_name": c, "description": [d], "synonyms": s}
                for c, (d, s) in sorted(colunas.items())
            ]
        tabelas.append(t)
    return {
        "version": 2,
        "config": {"sample_questions": sorted(
            [{"id": novo_id(), "question": [q]} for q in PERGUNTAS], key=lambda x: x["id"])},
        "data_sources": {"tables": tabelas},
        "instructions": {
            "text_instructions": [{"id": novo_id(), "content": [l + "\n" for l in INSTRUCOES.strip().split("\n")]}],
            "example_question_sqls": sorted(
                [{"id": novo_id(), "question": [q], "sql": [sql.strip()]} for q, sql in EXEMPLOS],
                key=lambda x: x["id"]),
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="field-toolbox")
    ap.add_argument("--warehouse", required=True)
    ap.add_argument("--space-id")
    ap.add_argument("--pasta", required=True, help="workspace folder for the space, e.g. /Users/<you>@<company>.com")
    a = ap.parse_args()

    for pergunta, sql in EXEMPLOS:
        print(f"ok ({testar(a.profile, a.warehouse, sql)} rows): {pergunta}")

    corpo = {"title": TITULO, "description": DESCRICAO, "warehouse_id": a.warehouse,
             "serialized_space": json.dumps(montar(), ensure_ascii=False)}
    if a.space_id:
        r = api(a.profile, "patch", f"/api/2.0/genie/spaces/{a.space_id}", corpo)
    else:
        r = api(a.profile, "post", "/api/2.0/genie/spaces", {**corpo, "parent_path": a.pasta})
    print(f"space: {r.get('space_id')} · {r.get('title')}")


if __name__ == "__main__":
    main()
