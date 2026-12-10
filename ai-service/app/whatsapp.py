"""POST /whatsapp: recebimento das mensagens do WhatsApp enviadas pela Evolution API (SQUAD1-102).

Autentica a chamada pelo segredo do webhook (EVOLUTION_WEBHOOK_SECRET em X-Webhook-Secret),
ignora eventos de outros tipos, mensagens enviadas pelo próprio chip (fromMe) e grupos, extrai e
normaliza o celular brasileiro com o 9º dígito (incluindo o formato novo @lid quando vem com
remoteJidAlt/senderPn), registra metadados seguros em log e responde 202 na hora.

A mensagem com celular e texto segue para o ritmo do bot (SQUAD1-143), que ignora a repetida ou
antiga, espera a pessoa terminar e responde depois. Foto, áudio e outros arquivos seguem com uma
marca ("[audio sem legenda]", "[imagem com legenda] ..."), para o agente pedir que a pessoa
escreva (regra 7 da S4.1, SQUAD1-141). A foto também tem a referência guardada, para entrar
no chamado que o bot abrir (SQUAD1-162).
"""

import hmac
import logging
import re
import time
from dataclasses import dataclass
from typing import Annotated, Any
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status

from app import bot_travas as travas
from app import fotos, midias
from app.config import settings
from app.ritmo import ritmo

logger = logging.getLogger(__name__)

router = APIRouter()

_PADRAO_CELULAR_CANONICO = re.compile(r"\+55[1-9]{2}9[0-9]{8}")
_EVENTOS_MENSAGEM = frozenset({"messages.upsert", "MESSAGES_UPSERT"})
_SUFIXOS_IGNORADOS = ("@g.us", "@broadcast", "@newsletter")
_MIDIAS_PARA_O_BOT = frozenset({"imagem", "video", "audio", "documento", "figurinha"})
_MARCA_DIGITADA = re.compile(
    r"^\[\s*(audio|áudio|imagem|foto|video|vídeo|documento|figurinha)", re.I
)


def conferir_segredo_evolution(x_webhook_secret: Annotated[str | None, Header()] = None) -> None:
    """Confere X-Webhook-Secret em tempo constante antes de processar o payload."""
    esperado = settings.evolution_webhook_secret
    if not esperado:
        logger.warning(
            "EVOLUTION_WEBHOOK_SECRET vazio: o recebimento do WhatsApp recusa toda chamada."
        )
    if (
        not esperado
        or x_webhook_secret is None
        or not hmac.compare_digest(x_webhook_secret.encode("utf-8"), esperado.encode("utf-8"))
    ):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Segredo do webhook Evolution inválido.",
        )


def normalizar_celular(numero: str | None) -> str | None:
    """Formato canônico do WhatsApp brasileiro: +55, DDD e celular com 9º dígito.

    Aceita espaços, máscara ou +55, e insere o 9º dígito em números antigos de 10 dígitos
    preservando o DDD 55. Retorna None se inválido.
    """
    texto = (numero or "").strip()
    if not texto or re.search(r"[^0-9\s()+.-]", texto):
        return None
    digitos = re.sub(r"\D", "", texto)
    if len(digitos) in (12, 13) and digitos.startswith("55"):
        digitos = digitos[2:]
    if len(digitos) == 10 and digitos[2] in "6789":
        digitos = digitos[:2] + "9" + digitos[2:]
    if len(digitos) != 11 or digitos[0] == "0" or digitos[1] == "0" or digitos[2] != "9":
        return None
    return f"+55{digitos}"


def mascarar_celular(celular: str | None) -> str:
    """Mascara o celular normalizado para registro em log (ex.: +55119****8888)."""
    if celular and _PADRAO_CELULAR_CANONICO.fullmatch(celular):
        return f"{celular[:6]}****{celular[-4:]}"
    return "invalido"


def eh_grupo_ou_broadcast(jid: str | None) -> bool:
    """Identifica JIDs de grupo, lista de transmissão ou canal do WhatsApp."""
    alvo = (jid or "").strip().lower()
    return any(alvo.endswith(sufixo) for sufixo in _SUFIXOS_IGNORADOS)


def _extrair_numero_de_jid(candidato: object) -> str | None:
    if not isinstance(candidato, str):
        return None
    valor = unquote(candidato).strip()
    if not valor:
        return None
    lower = valor.lower()
    if lower.endswith("@lid") or eh_grupo_ou_broadcast(lower):
        return None
    if "@" in valor:
        usuario, dominio = valor.split("@", 1)
        if dominio.lower() not in ("s.whatsapp.net", "c.us"):
            return None
        valor = usuario
    valor = valor.split(":", 1)[0]
    return normalizar_celular(valor)


def extrair_celular_evolution(chave: dict[str, Any], dados: dict[str, Any]) -> str | None:
    """Extrai e normaliza o celular de @s.whatsapp.net ou de @lid via remoteJidAlt/senderPn."""
    candidatos = (
        chave.get("remoteJid"),
        chave.get("remoteJidAlt"),
        chave.get("senderPn"),
        dados.get("senderPn"),
    )
    for candidato in candidatos:
        celular = _extrair_numero_de_jid(candidato)
        if celular is not None:
            return celular
    return None


def _desembrulhar_mensagem(mensagem: dict[str, Any]) -> dict[str, Any]:
    atual = mensagem
    for _ in range(4):
        proximo = None
        for envoltorio in (
            "ephemeralMessage",
            "viewOnceMessage",
            "viewOnceMessageV2",
            "documentWithCaptionMessage",
        ):
            bloco = atual.get(envoltorio)
            if isinstance(bloco, dict) and isinstance(bloco.get("message"), dict):
                proximo = bloco["message"]
                break
        if proximo is None:
            return atual
        atual = proximo
    return atual


def extrair_conteudo_evolution(mensagem: dict[str, Any]) -> tuple[str, str]:
    """Extrai texto (ou legenda) e identifica o tipo de mídia da mensagem Evolution."""
    conteudo = _desembrulhar_mensagem(mensagem)

    texto_simples = conteudo.get("conversation")
    if isinstance(texto_simples, str):
        return texto_simples, "nenhuma"

    estendida = conteudo.get("extendedTextMessage")
    if isinstance(estendida, dict) and isinstance(estendida.get("text"), str):
        return estendida["text"], "nenhuma"

    mapa_midias = (
        ("imageMessage", "imagem"),
        ("videoMessage", "video"),
        ("audioMessage", "audio"),
        ("documentMessage", "documento"),
        ("stickerMessage", "figurinha"),
    )
    for campo, tipo in mapa_midias:
        bloco = conteudo.get(campo)
        if isinstance(bloco, dict):
            legenda = bloco.get("caption")
            return (legenda if isinstance(legenda, str) else ""), tipo

    return "", "outro" if conteudo else "nenhuma"


@dataclass(frozen=True)
class MensagemWhatsApp:
    """Dados mínimos extraídos de uma mensagem recebida pela Evolution API."""

    message_id: str
    instancia: str
    celular: str | None
    texto: str
    midia: str


@router.post(
    "/whatsapp",
    status_code=status.HTTP_202_ACCEPTED,
    response_class=Response,
    dependencies=[Depends(conferir_segredo_evolution)],
)
async def receber_mensagem_whatsapp(request: Request) -> Response:
    """Recebe eventos da Evolution API, filtra chip próprio/grupos e registra em log."""
    try:
        payload = await request.json()
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="JSON inválido.") from erro

    if not isinstance(payload, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Corpo JSON deve ser um objeto.")

    evento = str(payload.get("event") or "")
    if evento not in _EVENTOS_MENSAGEM:
        return Response(status_code=status.HTTP_202_ACCEPTED)

    dados = payload.get("data")
    if not isinstance(dados, dict):
        return Response(status_code=status.HTTP_202_ACCEPTED)

    chave = dados.get("key")
    if not isinstance(chave, dict):
        return Response(status_code=status.HTTP_202_ACCEPTED)

    if chave.get("fromMe") is True:
        return Response(status_code=status.HTTP_202_ACCEPTED)

    remote_jid = chave.get("remoteJid")
    if isinstance(remote_jid, str) and eh_grupo_ou_broadcast(remote_jid):
        return Response(status_code=status.HTTP_202_ACCEPTED)

    corpo_msg = dados.get("message")
    texto, midia = (
        extrair_conteudo_evolution(corpo_msg) if isinstance(corpo_msg, dict) else ("", "nenhuma")
    )
    mensagem = MensagemWhatsApp(
        message_id=str(chave.get("id") or ""),
        instancia=str(payload.get("instance") or ""),
        celular=extrair_celular_evolution(chave, dados),
        texto=texto,
        midia=midia,
    )

    logger.info(
        "Mensagem WhatsApp recebida (Evolution): id=%s celular=%s tamanho_texto=%d midia=%s",
        mensagem.message_id or "sem-id",
        mascarar_celular(mensagem.celular),
        len(mensagem.texto),
        mensagem.midia,
    )

    texto_para_o_bot = texto_para_o_bot_de(mensagem)
    if mensagem.celular and not travas.numero_permitido(mensagem.celular):
        # Fora da prod, só os números de WHATSAPP_NUMEROS_PERMITIDOS (SQUAD1-148).
        logger.info("WhatsApp: número fora da lista de permitidos, ignorado")
        return Response(status_code=status.HTTP_202_ACCEPTED)
    if mensagem.celular and texto_para_o_bot:
        aceita = ritmo.receber(
            mensagem.celular,
            texto_para_o_bot,
            mensagem.message_id,
            _horario_da_mensagem(dados),
        )
        if aceita and mensagem.midia == "imagem" and isinstance(corpo_msg, dict):
            # SQUAD1-162: só a referência; a foto é baixada se o bot abrir o chamado.
            fotos.guardar(
                mensagem.celular,
                fotos.FotoRecebida(mensagem.message_id, _tamanho_da_foto(corpo_msg)),
                time.time(),
            )
        if aceita and mensagem.midia in ("audio", "imagem") and isinstance(corpo_msg, dict):
            # S4.2: o bot baixa e entende o áudio ou a foto antes de responder.
            bloco = _desembrulhar_mensagem(corpo_msg).get(
                "audioMessage" if mensagem.midia == "audio" else "imageMessage"
            )
            bloco = bloco if isinstance(bloco, dict) else {}
            midias.guardar(
                mensagem.celular,
                midias.MidiaRecebida(
                    mensagem.midia,
                    mensagem.message_id,
                    _inteiro(bloco.get("fileLength")),
                    _inteiro(bloco.get("seconds")),
                ),
                time.time(),
            )
    return Response(status_code=status.HTTP_202_ACCEPTED)


def _inteiro(valor: object) -> int | None:
    """fileLength e seconds vêm como número ou texto."""
    try:
        return int(valor) if valor is not None else None  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _tamanho_da_foto(mensagem: dict[str, Any]) -> int | None:
    """O tamanho que a mensagem declara (fileLength vem como número ou texto)."""
    bloco = _desembrulhar_mensagem(mensagem).get("imageMessage")
    valor = bloco.get("fileLength") if isinstance(bloco, dict) else None
    try:
        return int(valor) if valor is not None else None
    except (TypeError, ValueError):
        return None


def texto_para_o_bot_de(mensagem: MensagemWhatsApp) -> str:
    """O texto que vai para o agente. Mídia vai com uma marca: o agente não vê nem ouve e
    pede para a pessoa escrever; a legenda vale como texto (regra 7 da S4.1). Vazio: nada vai.
    """
    texto = mensagem.texto.strip()
    if mensagem.midia == "nenhuma":
        # Revisão de segurança (10/12): texto escrito que imita a marca de mídia ("[audio sem
        # legenda]") perde os colchetes, para não ser confundido com um áudio de verdade.
        if _MARCA_DIGITADA.match(texto):
            texto = "(" + texto[1:].replace("]", ")", 1)
        return texto
    # Reação, mensagem apagada ou editada e outros avisos ("outro") não pedem resposta.
    if mensagem.midia not in _MIDIAS_PARA_O_BOT:
        return ""
    if texto:
        return f"[{mensagem.midia} com legenda] {texto}"
    return f"[{mensagem.midia} sem legenda]"


def _horario_da_mensagem(dados: dict[str, Any]) -> float | None:
    """messageTimestamp da Evolution (segundos desde 1970), ou None se não vier."""
    valor = dados.get("messageTimestamp")
    if isinstance(valor, dict):  # alguns formatos mandam {"low": ..., "high": ...}
        valor = valor.get("low")
    try:
        return float(valor) if valor else None
    except (TypeError, ValueError):
        return None
