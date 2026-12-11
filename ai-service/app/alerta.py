"""POST /alerta: envio do alerta de urgente pelo WhatsApp, via Evolution API (SQUAD1-115, S3.3).

O banco (SQUAD1-106) cria um alerta por ocorrência quando a prioridade vira Urgente e chama esta
rota com o id do alerta. Responde 202 na hora e, em segundo plano:

1. lê os dados pela função dados_do_alerta (condomínio, título, quem relatou, horário, celular
   dos síndicos e quantas mensagens já saíram hoje);
2. fora da prod (ALERTA_ENVIAR falso), só registra o alerta como simulado;
3. na prod, reserva o alerta no banco (pendente vira enviando, e as mensagens entram na conta
   do dia de uma vez), e envia uma mensagem por síndico, uma a cada 3 segundos e até 50 por dia;
4. registra o resultado (enviado, simulado ou falha) pela função registrar_alerta. A falha
   nunca afeta a ocorrência.

Regras em docs/decisoes/2026-12-02-squad1-115-alerta-pela-evolution.md.
"""

import logging
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, Response, status
from pydantic import BaseModel

from app import banco
from app.banco import DadosDoAlerta
from app.config import settings
from app.webhook import conferir_segredo

logger = logging.getLogger(__name__)

router = APIRouter()

# Limites do envio (SQUAD1-146): volume baixo para o chip não ser banido. O limite do dia é uma
# proteção; o valor final é decisão do time.
LIMITE_POR_DIA = 50
INTERVALO_SEGUNDOS = 3.0
# Curto: enquanto envia, o alerta segura a vez de todos os outros. A Evolution só responde depois
# de entregar a mensagem ao WhatsApp, e o caminho passa pelo túnel.
TEMPO_LIMITE_EVOLUTION = httpx.Timeout(10.0, connect=5.0)
# Quanto um alerta espera a vez de enviar antes de desistir (e ficar pendente).
ESPERA_MAXIMA_DA_VEZ_SEGUNDOS = 60.0

# Os testes trocam por um httpx.MockTransport; em produção fica None (rede de verdade).
_transporte: httpx.BaseTransport | None = None

# Um envio por vez no processo: o intervalo de 3 s e a conta do dia valem para todos os alertas.
_envio = threading.Lock()
_ultimo_envio = 0.0


# --- Número ------------------------------------------------------------------------------


def normalizar_celular(numero: str | None) -> str | None:
    """Formato do WhatsApp: +55, DDD e o celular com o 9º dígito. None se não for celular.

    Aceita só dígitos ou com máscara, com ou sem 55, com ou sem o 9º dígito (números antigos).
    """
    digitos = re.sub(r"\D", "", numero or "")
    if len(digitos) in (12, 13) and digitos.startswith("55"):
        digitos = digitos[2:]
    if len(digitos) == 10 and digitos[2] in "6789":
        digitos = digitos[:2] + "9" + digitos[2:]
    if len(digitos) != 11 or digitos[0] == "0" or digitos[1] == "0" or digitos[2] != "9":
        return None
    return f"+55{digitos}"


# --- Texto -------------------------------------------------------------------------------


def ha_quanto(registrado_em: datetime, agora: datetime) -> str:
    minutos = max(0, int((agora - registrado_em).total_seconds() // 60))
    if minutos < 1:
        return "agora"
    if minutos < 60:
        return f"há {minutos} min"
    horas = minutos // 60
    if horas < 24:
        return f"há {horas} h"
    dias = horas // 24
    return "há 1 dia" if dias == 1 else f"há {dias} dias"


def link_da_ocorrencia(ocorrencia_id: UUID) -> str:
    # Link próprio da janela da ocorrência no quadro (SQUAD1-114). O login volta para ele.
    return f"{settings.app_url.rstrip('/')}/quadro?ocorrencia={ocorrencia_id}"


# Sem título curto, nada do relato vai no alerta: ele é texto livre do morador.
TITULO_PADRAO = "Nova ocorrência urgente"

# SQUAD1-174: sem título, o tipo de emergência que o bot detecta no relato, com texto fixo.
TITULOS_DE_EMERGENCIA = {
    "fogo": "Incêndio relatado",
    "gas": "Vazamento de gás relatado",
    "elevador": "Pessoa presa no elevador",
}

# Nomes das categorias do contrato da IA (app/contrato.py), com acento.
NOMES_DAS_CATEGORIAS = {
    "seguranca": "Segurança",
    "hidraulica": "Hidráulica",
    "eletrica": "Elétrica",
    "elevador": "Elevador",
    "convivencia": "Convivência",
    "estrutura": "Estrutura",
    "limpeza": "Limpeza",
    "outros": "Outros",
}

# Links e domínios: num alerta oficial, um link escrito pelo morador vira isca de golpe.
_LINK = re.compile(
    r"(?:https?://|www\.)\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|br|net|org|ly|io|me|app|link|site"
    r"|xyz|info|co)\b(?:/\S*)?",
    re.IGNORECASE,
)
# Marcas de formatação do WhatsApp.
_FORMATACAO = re.compile(r"[*_~`]")


def texto_seguro(texto: str | None, limite: int) -> str:
    """Uma linha só, sem links nem formatação do WhatsApp, cortada no limite.

    Nome, título e condomínio são texto livre: com quebra de linha e link, dariam para forjar
    uma linha "Abrir no Sindicondo" falsa dentro do alerta.
    """
    limpo = _FORMATACAO.sub("", _LINK.sub("", texto or ""))
    limpo = " ".join(limpo.split())
    if len(limpo) > limite:
        limpo = limpo[: limite - 1].rstrip() + "…"
    return limpo


def titulo_do_alerta(dados: DadosDoAlerta) -> str:
    """Título curto; sem ele, o tipo de emergência com texto fixo; sem nenhum, o padrão."""
    titulo = texto_seguro(dados.titulo, 80)
    if titulo:
        return titulo
    # Importado aqui: o bot importa o ritmo, que importa este módulo.
    from app.bot_agente import tipos_de_emergencia

    tipos = tipos_de_emergencia(dados.descricao or "")
    return " e ".join(TITULOS_DE_EMERGENCIA[tipo] for tipo in tipos) or TITULO_PADRAO


def montar_mensagem(dados: DadosDoAlerta, agora: datetime) -> str:
    """Do morador, só o nome de quem relatou e o local (SQUAD1-174), limpos. Nunca o relato,
    a unidade, o celular ou o e-mail."""
    condominio = texto_seguro(dados.nome_condominio, 80)
    relatado_por = texto_seguro(dados.relatado_por, 60)
    linhas = [f"🚨 *URGENTE · {condominio}*", titulo_do_alerta(dados)]
    categoria = NOMES_DAS_CATEGORIAS.get(dados.categoria or "")
    if categoria:
        linhas.append(f"Categoria: {categoria}")
    local = texto_seguro(dados.local, 80)
    if local:
        linhas.append(f"Local: {local}")
    registrado_em = dados.registrado_em
    if registrado_em.tzinfo is None:
        registrado_em = registrado_em.replace(tzinfo=UTC)
    quando = ha_quanto(registrado_em, agora)
    if relatado_por:
        linhas.append(f"Relatado por {relatado_por} · {quando}")
    else:
        linhas.append(f"Registrado {quando}")
    linhas.append("")
    linhas.append("Abra no Sindicondo:")
    linhas.append(link_da_ocorrencia(dados.ocorrencia_id))
    return "\n".join(linhas)


# --- Evolution API ----------------------------------------------------------------------

# (para, texto) -> identificador da mensagem na Evolution. Os testes passam um dublê.
Enviador = Callable[[str, str], str]


class EvolutionNaoConfigurada(RuntimeError):
    """Falta EVOLUTION_URL, EVOLUTION_API_KEY ou EVOLUTION_INSTANCIA."""


class NumeroSemWhatsApp(RuntimeError):
    """A Evolution respondeu que o número não tem WhatsApp (400 com exists: false)."""


def _sem_whatsapp(resposta: httpx.Response) -> bool:
    try:
        itens = resposta.json().get("response", {}).get("message", [])
    except (ValueError, AttributeError):
        return False
    return isinstance(itens, list) and any(
        isinstance(i, dict) and i.get("exists") is False for i in itens
    )


def enviar_pela_evolution(para: str, texto: str) -> str:
    """Levanta httpx.HTTPStatusError se a Evolution recusar. Nunca registra a chave."""
    url = settings.evolution_url.rstrip("/")
    if not (url and settings.evolution_api_key and settings.evolution_instancia):
        raise EvolutionNaoConfigurada("Evolution sem endereço, chave ou instância.")
    with httpx.Client(
        base_url=url,
        headers={"apikey": settings.evolution_api_key},
        timeout=TEMPO_LIMITE_EVOLUTION,
        transport=_transporte,
    ) as cliente:
        resposta = cliente.post(
            f"/message/sendText/{settings.evolution_instancia}",
            # A Evolution quer só os dígitos: 55, DDD e o celular.
            json={"number": para.lstrip("+"), "text": texto},
        )
        if resposta.status_code == 400 and _sem_whatsapp(resposta):
            raise NumeroSemWhatsApp("Número sem WhatsApp.")
        resposta.raise_for_status()
        # 2xx: a mensagem já saiu. Um corpo inesperado não pode virar falha.
        try:
            return str(resposta.json().get("key", {}).get("id", ""))
        except (ValueError, AttributeError):
            return ""


def mostrar_digitando(para: str, segundos: float) -> None:
    """Mostra "digitando…" para o celular por alguns segundos (SQUAD1-163).

    A Evolution segura a chamada por esse tempo e depois tira o "digitando…" sozinha, então ele
    nunca fica pendurado. Não é mensagem: não entra na fila de 3 segundos entre envios.
    Levanta httpx.HTTPStatusError se a Evolution recusar. Nunca registra a chave.
    """
    url = settings.evolution_url.rstrip("/")
    if not (url and settings.evolution_api_key and settings.evolution_instancia):
        raise EvolutionNaoConfigurada("Evolution sem endereço, chave ou instância.")
    with httpx.Client(
        base_url=url,
        headers={"apikey": settings.evolution_api_key},
        # A resposta só volta depois do tempo do "digitando…".
        timeout=httpx.Timeout(segundos + 10.0, connect=5.0),
        transport=_transporte,
    ) as cliente:
        resposta = cliente.post(
            f"/chat/sendPresence/{settings.evolution_instancia}",
            json={
                "number": para.lstrip("+"),
                "presence": "composing",
                "delay": int(segundos * 1000),
            },
        )
        resposta.raise_for_status()


def _descrever(erro: Exception) -> str:
    """Tipo do erro e o código HTTP. Nunca o número, o texto nem o token."""
    if isinstance(erro, httpx.HTTPStatusError):
        return f"{type(erro).__name__} {erro.response.status_code}"
    return type(erro).__name__


# --- Processamento -----------------------------------------------------------------------


def _esperar_intervalo(relogio: Callable[[], float], dormir: Callable[[float], None]) -> None:
    global _ultimo_envio
    espera = _ultimo_envio + INTERVALO_SEGUNDOS - relogio()
    if espera > 0:
        dormir(espera)
    _ultimo_envio = relogio()


def destinos_do_alerta(celulares: list[str]) -> list[str]:
    """Celulares válidos, sem repetição (dois síndicos com o mesmo número recebem uma vez)."""
    return list(dict.fromkeys(n for n in map(normalizar_celular, celulares) if n))


def processar_alerta(
    alerta_id: UUID,
    *,
    enviar: Enviador = enviar_pela_evolution,
    agora: Callable[[], datetime] = lambda: datetime.now(UTC),
    relogio: Callable[[], float] = time.monotonic,
    dormir: Callable[[float], None] = time.sleep,
) -> None:
    """Envia ou simula o alerta e registra o resultado. Levanta exceção só se o banco falhar."""
    # Fora da trava: aviso repetido ou de alerta que não existe não espera os envios dos outros.
    dados = banco.buscar_dados_do_alerta(alerta_id)
    if dados is None:
        logger.warning("Alerta %s não encontrado.", alerta_id)
        return
    if dados.situacao != "pendente":
        logger.info("Alerta %s já foi tratado (%s).", alerta_id, dados.situacao)
        return

    destinos = destinos_do_alerta(dados.celulares)
    if not destinos:
        banco.registrar_alerta(alerta_id, "falha", "Nenhum síndico com celular válido.", 0)
        return
    if not settings.alerta_enviar:
        banco.registrar_alerta(
            alerta_id, "simulado", f"Simulado fora da prod: {len(destinos)} destinatário(s).", 0
        )
        return

    # Com prazo: uma rajada de avisos não pode prender todas as threads do serviço. O alerta que
    # não conseguiu a vez continua pendente.
    if not _envio.acquire(timeout=ESPERA_MAXIMA_DA_VEZ_SEGUNDOS):
        logger.warning("Alerta %s esperou demais pela vez de enviar: fica pendente.", alerta_id)
        return
    try:
        # O banco troca pendente por enviando e reserva as mensagens do dia de uma vez. Só um
        # aviso consegue: um repetido, ou outro processo, recebe "ocupado" e não reenvia.
        reserva = banco.reservar_alerta(alerta_id, len(destinos), LIMITE_POR_DIA)
        if reserva == "ocupado":
            logger.info("Alerta %s já está sendo tratado.", alerta_id)
            return
        if reserva == "limite":
            banco.registrar_alerta(
                alerta_id, "falha", f"Limite de {LIMITE_POR_DIA} mensagens por dia.", 0
            )
            return

        texto = montar_mensagem(dados, agora())
        enviadas = 0
        erros: list[str] = []
        for destino in destinos:
            _esperar_intervalo(relogio, dormir)
            try:
                enviar(destino, texto)
                enviadas += 1
            except Exception as erro:
                erros.append(_descrever(erro))
    finally:
        _envio.release()

    if enviadas:
        detalhe = f"Enviado para {enviadas} de {len(destinos)} destinatário(s)."
        if erros:
            detalhe += f" Falhas: {', '.join(erros)}."
        situacao = "enviado"
    else:
        detalhe, situacao = f"Envio falhou: {', '.join(erros)}.", "falha"
    try:
        banco.registrar_alerta(alerta_id, situacao, detalhe, enviadas)
    except Exception as erro:
        # As mensagens já saíram: o alerta fica em "enviando" e não é reenviado.
        logger.error(
            "Alerta %s: %d mensagem(ns) enviada(s), mas o registro falhou (%s).",
            alerta_id,
            enviadas,
            _descrever(erro),
        )
        return
    logger.info("Alerta %s: %d de %d enviado(s).", alerta_id, enviadas, len(destinos))


def processar_sem_derrubar(alerta_id: UUID) -> None:
    """Segundo plano: uma falha do banco fica no log; o alerta continua pendente."""
    try:
        processar_alerta(alerta_id)
    except Exception as erro:
        logger.warning("Falha ao processar o alerta %s (%s).", alerta_id, _descrever(erro))


class AvisoAlerta(BaseModel):
    id: UUID


@router.post(
    "/alerta",
    status_code=status.HTTP_202_ACCEPTED,
    response_class=Response,
    dependencies=[Depends(conferir_segredo)],
)
def receber_alerta(aviso: AvisoAlerta, tarefas: BackgroundTasks) -> Response:
    """Aviso do gatilho do alerta (SQUAD1-106). Só o id do alerta é usado."""
    tarefas.add_task(processar_sem_derrubar, aviso.id)
    return Response(status_code=status.HTTP_202_ACCEPTED)
