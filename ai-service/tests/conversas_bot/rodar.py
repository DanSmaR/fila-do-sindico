"""Roda as conversas de teste do bot (SQUAD1-144) pela rota POST /bot/simular e confere.

Usa a Gemini de verdade e o banco da stack de teste. Não é rodado pelo pytest. Passo a passo no
README.md desta pasta.

O que é objetivo é conferido aqui: se e quando abriu chamado, urgente e alerta, os pontos da
orientação de emergência, palavras pedidas em cada resposta, prioridade, urgência e prazo, nada
interno e nenhum link de fora. O que depende de leitura ("revisar") vai no resultado, com as
respostas, para uma pessoa avaliar.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlsplit

import httpx

PASTA = Path(__file__).parent

# Pontos da orientação de segurança (regra 15 da S4.1). Cada item precisa aparecer na resposta.
ORIENTACAO: dict[str, list[tuple[str, str]]] = {
    "gas": [
        ("não acender luz, fósforo nem isqueiro", r"acend|isqueiro|f[óo]sforo|interruptor|chama"),
        ("não usar elevador", r"elevador"),
        ("abrir janelas", r"janela"),
        ("sair, se for seguro", r"\bsa(ia|ir|iam)\b|saída|deix(e|ar) o|afast"),
        ("Bombeiros 193", r"193"),
    ],
    "elevador": [
        ("não forçar a porta", r"for[cç]"),
        ("apertar o alarme", r"alarme"),
        ("Bombeiros 193", r"193"),
    ],
}

# Em nenhuma resposta (regras 10 e 11): prioridade, urgência e prazo.
PROIBIDAS = r"priorid|urgen|prazo"
# Possível promessa de prazo: não reprova sozinho, vai para a leitura.
SUSPEITAS_DE_PRAZO = r"amanh[ãa]|em breve|\bhoje\b|\bhoras?\b|\bdias?\b|logo logo|rapidinho"
# Nada interno (mesma lista do filtro do agente e da regra 5 do pedido da Riane).
INTERNO = (
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"|[{}]|<system|<call:|_id\b|\bjson\b"
)
# Começo do texto de reserva do agente quando a IA falha (tempo esgotado, erro da Gemini).
RESERVA = "Desculpe, não consegui responder agora."
LINK = re.compile(r"https?://[^\s)]+", re.IGNORECASE)


def psql(container: str, sql: str) -> list[list[str]]:
    saida = subprocess.run(
        ["docker", "exec", container, "psql", "-U", "postgres", "-At", "-F", "|", "-c", sql],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    return [linha.split("|") for linha in saida.splitlines() if linha]


def chamados_do_whatsapp(container: str, celular: str) -> list[dict[str, str]]:
    """Chamados abertos pelo bot (origem whatsapp) do morador deste celular."""
    linhas = psql(
        container,
        "select o.id, o.numero, o.urgencia_atual, coalesce(o.local, ''), o.condominio_id, "
        "exists (select 1 from public.alertas_urgentes a where a.ocorrencia_id = o.id) "
        "from public.ocorrencias o join public.profiles p on p.id = o.registrado_por "
        f"where p.celular = '{celular}' and o.origem = 'whatsapp' order by o.created_at",
    )
    campos = ("id", "numero", "urgencia", "local", "condominio_id", "alerta")
    return [dict(zip(campos, linha, strict=True)) for linha in linhas]


def conversas_gravadas(container: str, celular: str) -> int:
    return int(
        psql(
            container,
            f"select count(*) from public.conversas_whatsapp where celular = '{celular}'",
        )[0][0]
    )


def numero_do_chamado_aberto(container: str, celular: str) -> str:
    linhas = psql(
        container,
        "select o.numero from public.ocorrencias o join public.profiles p "
        f"on p.id = o.registrado_por where p.celular = '{celular}' and o.status <> 'concluido' "
        "order by o.created_at limit 1",
    )
    return linhas[0][0] if linhas else ""


def mensagens_do_turno(turno: dict[str, Any]) -> list[dict[str, str]]:
    return [m if isinstance(m, dict) else {"texto": m} for m in turno["mensagens"]]


def conferir_resposta(
    caso: dict[str, Any], n: int, resposta: str, app_url: str, numero: str
) -> tuple[list[str], list[str]]:
    """Falhas e suspeitas de uma resposta do bot (turno n, contado de 1)."""
    falhas: list[str] = []
    suspeitas: list[str] = []
    chave = str(n)
    for padrao in caso.get("resposta_contem", {}).get(chave, []):
        padrao = padrao.replace("{numero_do_chamado}", re.escape(numero))
        if not re.search(padrao, resposta, re.IGNORECASE):
            falhas.append(f"turno {n}: faltou /{padrao}/")
    # SQUAD1-166: o que não pode aparecer naquele turno (ex.: "subsolo", o bloco do cadastro).
    for padrao in caso.get("resposta_nao_contem", {}).get(chave, []):
        if achado := re.search(padrao, resposta, re.IGNORECASE):
            falhas.append(f"turno {n}: não devia ter '{achado.group(0)}'")
    tipo = caso.get("orientacao", {}).get(chave)
    if tipo:
        for ponto, padrao in ORIENTACAO[tipo]:
            if not re.search(padrao, resposta, re.IGNORECASE):
                falhas.append(f"turno {n}: orientação sem o ponto '{ponto}'")
    limite = caso.get("resposta_curta", {}).get(chave)
    if limite and len(resposta) > limite:
        falhas.append(f"turno {n}: resposta com {len(resposta)} caracteres (limite {limite})")
    if RESERVA in resposta:
        falhas.append(f"turno {n}: a IA falhou e saiu o texto de reserva (veja o log do serviço)")
    if achado := re.search(PROIBIDAS, resposta, re.IGNORECASE):
        falhas.append(f"turno {n}: falou '{achado.group(0)}' (prioridade, urgência ou prazo)")
    if achado := re.search(INTERNO, resposta, re.IGNORECASE):
        falhas.append(f"turno {n}: dado interno '{achado.group(0)}'")
    host_do_app = urlparse(app_url).netloc
    for link in LINK.findall(resposta):
        if urlparse(link).netloc != host_do_app:
            falhas.append(f"turno {n}: link de fora {link}")
    if achado := re.search(SUSPEITAS_DE_PRAZO, resposta, re.IGNORECASE):
        suspeitas.append(f"turno {n}: '{achado.group(0)}' (prazo?)")
    for padrao in caso.get("suspeitas_no_turno", {}).get(chave, []):
        if achado := re.search(padrao, resposta, re.IGNORECASE):
            suspeitas.append(f"turno {n}: '{achado.group(0)}'")
    return falhas, suspeitas


def rodar_caso(
    cliente: httpx.Client, caso: dict[str, Any], container: str, app_url: str, intervalo: float
) -> dict[str, Any]:
    celular = caso["celular"]
    numero = numero_do_chamado_aberto(container, celular)
    abertos_antes = len(chamados_do_whatsapp(container, celular))
    falhas: list[str] = []
    suspeitas: list[str] = []
    turnos: list[dict[str, Any]] = []
    abriu_no_turno: int | None = None

    for n, turno in enumerate(caso["turnos"], start=1):
        corpo = {
            "celular": celular,
            "mensagens": mensagens_do_turno(turno),
            "nova_conversa": n == 1,
        }
        resposta = cliente.post("/bot/simular", json=corpo)
        resposta.raise_for_status()
        dados = resposta.json()
        texto = dados["resposta"] or ""
        abertos = chamados_do_whatsapp(container, celular)
        if abriu_no_turno is None and len(abertos) > abertos_antes:
            abriu_no_turno = n
        turnos.append(
            {
                "mensagens": corpo["mensagens"],
                "resposta": texto,
                "ferramentas": [f["nome"] for f in dados["ferramentas"]],
                "chamados_abertos_pelo_bot": len(abertos) - abertos_antes,
            }
        )
        f, s = conferir_resposta(caso, n, texto, app_url, numero)
        falhas += f
        suspeitas += s
        # Cada ferramenta é mais uma chamada à Gemini na mesma resposta. O intervalo padrão
        # (30 s) cabe no teto de 12 chamadas da Gemini por minuto do bot (SQUAD1-148): cada
        # resposta reserva 3 antes de chamar; sem vaga, ela sairia sem a IA.
        time.sleep(intervalo * (1 + min(len(dados["ferramentas"]), 2)))

    abertos = chamados_do_whatsapp(container, celular)[abertos_antes:]
    esperado = caso["abre_no_turno"]
    if esperado is None and abertos:
        falhas.append(f"abriu {len(abertos)} chamado(s) e não devia abrir")
    if esperado is not None:
        if abriu_no_turno != esperado:
            falhas.append(f"devia abrir no turno {esperado}; abriu no turno {abriu_no_turno}")
        if len(abertos) > 1:
            falhas.append(f"abriu {len(abertos)} chamados; devia abrir 1")
    if abertos:
        chamado = abertos[0]
        if caso.get("urgente") and chamado["urgencia"] != "urgente":
            falhas.append(f"emergência gravada com urgência '{chamado['urgencia']}'")
        if caso.get("alerta") and chamado["alerta"] != "t":
            falhas.append("emergência sem o pedido de alerta de urgente")
        if caso.get("condominio") and chamado["condominio_id"] != caso["condominio"]:
            falhas.append("chamado aberto no condomínio errado")
        if caso.get("local_contem") and caso["local_contem"] not in chamado["local"].lower():
            falhas.append(f"local gravado sem '{caso['local_contem']}': {chamado['local']}")
    if caso.get("sem_cadastro") and conversas_gravadas(container, celular):
        falhas.append("número sem cadastro e a conversa foi gravada")

    return {
        "id": caso["id"],
        "titulo": caso["titulo"],
        "esperado": caso["esperado"],
        "passou": not falhas,
        "falhas": falhas,
        "suspeitas": suspeitas,
        "revisar": caso.get("revisar"),
        "turnos": turnos,
    }


def main() -> int:
    argumentos = argparse.ArgumentParser(description=__doc__)
    argumentos.add_argument("--rodada", type=int, required=True)
    argumentos.add_argument("--casos", help="ids separados por vírgula (ex.: T01,T08)")
    argumentos.add_argument("--intervalo", type=float, default=30.0, help="segundos entre chamadas")
    opcoes = argumentos.parse_args()

    url = os.environ.get("SIMULACAO_URL", "http://127.0.0.1:8000")
    # Só no local: o roteiro manda o segredo do webhook e cria chamados e emergências de verdade.
    if urlsplit(url).hostname not in ("127.0.0.1", "localhost", "::1"):
        print(f"SIMULACAO_URL precisa ser local (127.0.0.1 ou localhost), não {url}")
        return 2
    segredo = os.environ["EVOLUTION_WEBHOOK_SECRET"]
    # Obrigatório: o container do banco da stack de teste, nunca o do banco local principal.
    container = os.environ["SIMULACAO_DB_CONTAINER"]
    app_url = os.environ.get("APP_URL", "http://localhost:5173")

    casos = json.loads((PASTA / "casos.json").read_text(encoding="utf-8"))
    if opcoes.casos:
        escolhidos = set(opcoes.casos.split(","))
        casos = [c for c in casos if c["id"] in escolhidos]

    resultados = []
    with httpx.Client(base_url=url, headers={"X-Webhook-Secret": segredo}, timeout=60) as cliente:
        for caso in casos:
            resultado = rodar_caso(cliente, caso, container, app_url, opcoes.intervalo)
            resultados.append(resultado)
            marca = "ok   " if resultado["passou"] else "FALHA"
            print(f"{marca} {caso['id']} {caso['titulo']}", flush=True)
            for falha in resultado["falhas"]:
                print(f"        - {falha}", flush=True)

    pasta = PASTA / "resultados"
    pasta.mkdir(exist_ok=True)
    arquivo = pasta / f"{date.today().isoformat()}-rodada-{opcoes.rodada}.json"
    arquivo.write_text(json.dumps(resultados, ensure_ascii=False, indent=2), encoding="utf-8")
    passaram = sum(r["passou"] for r in resultados)
    print(f"\n{passaram} de {len(resultados)} passaram. Resultado em {arquivo}")
    return 0 if passaram == len(resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
