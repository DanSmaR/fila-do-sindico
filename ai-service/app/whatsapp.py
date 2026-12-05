"""POST /whatsapp: recebimento das mensagens enviadas ao WhatsApp pelo Twilio (SQUAD1-102).

Nesta etapa, a rota apenas autentica a assinatura do Twilio (X-Twilio-Signature), normaliza o
número brasileiro com o 9º dígito (alinhado à S3.1 e à S3.3), registra o recebimento em log sem
expor dados pessoais nem conteúdo da mensagem e responde TwiML vazio (<Response></Response>).
"""

import base64
import hashlib
import hmac
import logging
import re
from dataclasses import dataclass
from typing import Annotated
from urllib.parse import parse_qsl

from fastapi import APIRouter, Header, HTTPException, Request, Response, status

from app.config import settings

logger = logging.getLogger(__name__)

router = APIRouter()

RESPOSTA_TWIML_VAZIA = "<Response></Response>"
_PADRAO_CELULAR_CANONICO = re.compile(r"\+55[1-9]{2}9[0-9]{8}")
_LIMITE_MIDIAS_LOG = 10


def normalizar_celular(numero: str | None) -> str | None:
    """Formato canônico do WhatsApp brasileiro: +55, DDD e celular com 9º dígito.

    Aceita o prefixo ``whatsapp:``, espaços ou máscara comum, com ou sem +55, e insere o 9º
    dígito em celulares antigos de 10 dígitos preservando o DDD 55. Retorna None se inválido.
    """
    texto = re.sub(r"^whatsapp:", "", (numero or "").strip(), flags=re.IGNORECASE)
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


def url_publica(request: Request) -> str:
    """Reconstrói a URL pública chamada pelo Twilio respeitando cabeçalhos do proxy."""
    proto_cabecalho = request.headers.get("x-forwarded-proto", "")
    esquema = (
        proto_cabecalho.split(",")[0].strip() if proto_cabecalho else request.url.scheme
    ).lower()
    host_cabecalho = request.headers.get("x-forwarded-host", "")
    host = (
        host_cabecalho.split(",")[0].strip()
        if host_cabecalho
        else request.headers.get("host") or request.url.netloc
    )
    consulta = f"?{request.url.query}" if request.url.query else ""
    return f"{esquema}://{host}{request.url.path}{consulta}"


def calcular_assinatura_twilio(url: str, parametros: list[tuple[str, str]], auth_token: str) -> str:
    """Calcula a assinatura HMAC-SHA1 oficial do webhook do Twilio em Base64."""
    ordenados = sorted(parametros, key=lambda par: par[0])
    base = url + "".join(f"{chave}{valor}" for chave, valor in ordenados)
    resumo = hmac.new(auth_token.encode("utf-8"), base.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(resumo).decode("ascii")


def assinatura_twilio_valida(
    url: str, parametros: list[tuple[str, str]], assinatura: str | None, auth_token: str
) -> bool:
    """Confere a assinatura X-Twilio-Signature em tempo constante."""
    if not auth_token or not assinatura:
        return False
    esperada = calcular_assinatura_twilio(url, parametros, auth_token)
    try:
        return hmac.compare_digest(esperada.encode("ascii"), assinatura.encode("ascii"))
    except UnicodeEncodeError:
        return False


@dataclass(frozen=True)
class MensagemWhatsApp:
    """Dados mínimos extraídos de uma mensagem recebida pelo webhook do Twilio."""

    message_sid: str
    celular: str | None
    texto: str
    num_midias: int
    tipos_midia: tuple[str, ...]


def extrair_mensagem(parametros: list[tuple[str, str]]) -> MensagemWhatsApp:
    """Extrai e normaliza os campos do formulário urlencoded enviado pelo Twilio."""
    dados = dict(parametros)
    try:
        num_midias = max(0, int(dados.get("NumMedia", "0")))
    except ValueError:
        num_midias = 0
    tipos = tuple(
        dados[f"MediaContentType{i}"]
        for i in range(min(num_midias, _LIMITE_MIDIAS_LOG))
        if dados.get(f"MediaContentType{i}")
    )
    return MensagemWhatsApp(
        message_sid=dados.get("MessageSid", ""),
        celular=normalizar_celular(dados.get("From")),
        texto=dados.get("Body", ""),
        num_midias=num_midias,
        tipos_midia=tipos,
    )


@router.post("/whatsapp")
async def receber_mensagem_whatsapp(
    request: Request,
    x_twilio_signature: Annotated[str | None, Header(alias="X-Twilio-Signature")] = None,
) -> Response:
    """Recebe mensagens do WhatsApp via Twilio, registra em log e devolve TwiML vazio."""
    corpo = (await request.body()).decode("utf-8", errors="replace")
    parametros = parse_qsl(corpo, keep_blank_values=True)

    token = settings.twilio_auth_token
    if not token:
        logger.warning("TWILIO_AUTH_TOKEN vazio: o recebimento do WhatsApp recusa toda chamada.")
    if not assinatura_twilio_valida(url_publica(request), parametros, x_twilio_signature, token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Assinatura do Twilio inválida.",
        )

    mensagem = extrair_mensagem(parametros)
    logger.info(
        "Mensagem WhatsApp recebida: sid=%s celular=%s tamanho_texto=%d midias=%d",
        mensagem.message_sid or "sem-sid",
        mascarar_celular(mensagem.celular),
        len(mensagem.texto),
        mensagem.num_midias,
    )
    return Response(
        content=RESPOSTA_TWIML_VAZIA,
        status_code=status.HTTP_200_OK,
        media_type="application/xml",
    )
