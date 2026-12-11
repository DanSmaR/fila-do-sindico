"""Fotos que o morador manda pelo WhatsApp e entram no chamado aberto pelo bot (SQUAD1-162).

O webhook só guarda a referência da foto (id da mensagem), sem baixar nada. Quando o bot abre o
chamado, depois de enviar a resposta, cada foto é baixada pela Evolution, conferida (tipo real
pelos primeiros bytes, não pelo que a mensagem diz, e até 5 MB), enviada ao bucket privado
fotos_chamados do Supabase Storage e ligada ao chamado pela função bot_anexar_foto.

Decisões da Riane (10/12): até 3 fotos por chamado, de até 5 MB; valem as fotos desde o começo
do assunto até o "pode"; depois de aberto, foto não entra; em emergência o bot não pede foto.
"""

import base64
import binascii
import logging
from dataclasses import dataclass
from uuid import UUID, uuid4

import httpx

from app import bot_ferramentas as ferramentas
from app.banco import _cabecalhos
from app.config import settings

logger = logging.getLogger(__name__)

FOTOS_MAXIMAS = 3
TAMANHO_MAXIMO_BYTES = 5 * 1024 * 1024
BUCKET = "fotos_chamados"
# Quanto tempo a referência da foto fica guardada sem o bot responder (mesmo prazo da conversa).
FOTO_EXPIRA_SEGUNDOS = 3 * 60 * 60
# Por número, para uma enxurrada de fotos não encher a memória.
FOTOS_GUARDADAS_POR_NUMERO = 10
EXTENSOES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
TEMPO_LIMITE = httpx.Timeout(30.0, connect=5.0)

# Os testes trocam por um httpx.MockTransport; em produção fica None (rede de verdade).
_transporte: httpx.BaseTransport | None = None


@dataclass(frozen=True)
class FotoRecebida:
    message_id: str
    # O que a mensagem diz; o tipo que vale é o dos primeiros bytes do arquivo.
    tamanho_declarado: int | None = None


_recebidas: dict[str, list[tuple[float, FotoRecebida]]] = {}


def guardar(celular: str, foto: FotoRecebida, agora: float) -> None:
    """Guarda a referência da foto que chegou pelo webhook, até o bot responder."""
    if not foto.message_id:
        return
    for numero in [
        n
        for n, lista in _recebidas.items()
        if all(agora - t > FOTO_EXPIRA_SEGUNDOS for t, _ in lista)
    ]:
        del _recebidas[numero]
    lista = _recebidas.setdefault(celular, [])
    if any(f.message_id == foto.message_id for _, f in lista):
        return
    if len(lista) >= FOTOS_GUARDADAS_POR_NUMERO:
        return
    lista.append((agora, foto))


def retirar(celular: str) -> list[FotoRecebida]:
    """As fotos que chegaram desde a última resposta, na ordem em que chegaram."""
    return [foto for _, foto in _recebidas.pop(celular, [])]


def esquecer() -> None:
    """Para os testes: começa sem nenhuma foto guardada."""
    _recebidas.clear()


def tipo_real(dados: bytes) -> str | None:
    """O tipo pela assinatura do arquivo. Só JPEG, PNG e WebP; o resto é recusado."""
    if dados.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if dados.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(dados) >= 12 and dados[:4] == b"RIFF" and dados[8:12] == b"WEBP":
        return "image/webp"
    return None


class FotoRecusada(Exception):
    """A foto não é imagem aceita, é grande demais ou não veio."""


def baixar(foto: FotoRecebida) -> bytes:
    """Baixa a foto pela Evolution (o WhatsApp entrega a mídia cifrada; a Evolution decifra)."""
    url = settings.evolution_url.rstrip("/")
    if not (url and settings.evolution_api_key and settings.evolution_instancia):
        raise FotoRecusada("Evolution não configurada")
    if foto.tamanho_declarado and foto.tamanho_declarado > TAMANHO_MAXIMO_BYTES:
        raise FotoRecusada("acima de 5 MB")
    with httpx.Client(
        base_url=url,
        headers={"apikey": settings.evolution_api_key},
        timeout=TEMPO_LIMITE,
        transport=_transporte,
    ) as cliente:
        resposta = cliente.post(
            f"/chat/getBase64FromMediaMessage/{settings.evolution_instancia}",
            json={"message": {"key": {"id": foto.message_id}}, "convertToMp4": False},
        )
        resposta.raise_for_status()
        corpo = resposta.json()
    texto = corpo.get("base64") if isinstance(corpo, dict) else None
    if not isinstance(texto, str) or not texto:
        raise FotoRecusada("sem conteúdo")
    # Base64 ocupa 4/3 do arquivo: confere antes de decodificar.
    if len(texto) > TAMANHO_MAXIMO_BYTES * 4 // 3 + 8:
        raise FotoRecusada("acima de 5 MB")
    try:
        dados = base64.b64decode(texto, validate=True)
    except (binascii.Error, ValueError) as erro:
        raise FotoRecusada("conteúdo inválido") from erro
    if not dados or len(dados) > TAMANHO_MAXIMO_BYTES:
        raise FotoRecusada("acima de 5 MB" if dados else "sem conteúdo")
    return dados


def enviar_ao_storage(caminho: str, dados: bytes, tipo: str) -> None:
    """Envia ao bucket privado, com a chave secreta (só o ai-service grava)."""
    chave = settings.supabase_secret_key
    if not (settings.supabase_url and chave):
        raise FotoRecusada("Supabase não configurado")
    with httpx.Client(
        base_url=f"{settings.supabase_url.rstrip('/')}/storage/v1",
        headers=_cabecalhos(chave),
        timeout=TEMPO_LIMITE,
        transport=_transporte,
    ) as cliente:
        resposta = cliente.post(
            f"/object/{BUCKET}/{caminho}",
            content=dados,
            headers={"Content-Type": tipo, "x-upsert": "false"},
        )
        resposta.raise_for_status()


def apagar_do_storage(caminho: str) -> None:
    """Apaga o arquivo que o banco recusou, para não ficar sem dono no bucket (revisão 10/12)."""
    with httpx.Client(
        base_url=f"{settings.supabase_url.rstrip('/')}/storage/v1",
        headers=_cabecalhos(settings.supabase_secret_key),
        timeout=TEMPO_LIMITE,
        transport=_transporte,
    ) as cliente:
        cliente.delete(f"/object/{BUCKET}/{caminho}").raise_for_status()


def anexar(celular: str, ocorrencia_id: UUID, fotos: list[FotoRecebida]) -> int:
    """Anexa ao chamado até 3 fotos. Uma foto que falha não impede as outras. Devolve quantas
    entraram. Sem o celular nem o conteúdo no log."""
    anexadas = 0
    for foto in fotos[:FOTOS_MAXIMAS]:
        try:
            dados = baixar(foto)
            tipo = tipo_real(dados)
            if tipo is None:
                raise FotoRecusada("não é JPEG, PNG nem WebP")
            caminho = f"{ocorrencia_id}/{uuid4()}.{EXTENSOES[tipo]}"
            enviar_ao_storage(caminho, dados, tipo)
            try:
                ferramentas.anexar_foto(celular, ocorrencia_id, caminho, tipo, len(dados))
            except Exception:
                try:
                    apagar_do_storage(caminho)
                except Exception as erro_ao_apagar:
                    logger.warning(
                        "WhatsApp: foto recusada ficou no bucket (%s)",
                        type(erro_ao_apagar).__name__,
                    )
                raise
            anexadas += 1
        except FotoRecusada as erro:
            logger.warning("WhatsApp: foto não anexada (%s)", erro)
        except Exception as erro:
            logger.warning("WhatsApp: falha ao anexar foto (%s)", type(erro).__name__)
    if fotos:
        logger.info("WhatsApp: %d de %d foto(s) anexada(s) ao chamado", anexadas, len(fotos))
    return anexadas
