"""Fotos do WhatsApp no chamado aberto pelo bot (SQUAD1-162).

Sem rede: a Evolution, o Storage e o banco são trocados por um httpx.MockTransport.
"""

import base64
import json
import re
from uuid import UUID

import httpx
import pytest

from app import banco, fotos
from app import bot_ferramentas as ferramentas
from app.config import settings

CELULAR = "+5511999998888"
OCORRENCIA = UUID("00000000-0000-0000-0000-000000000901")
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"0" * 100
GIF = b"GIF89a" + b"0" * 100
PDF = b"%PDF-1.7" + b"0" * 100


@pytest.fixture(autouse=True)
def configuracao(monkeypatch):
    monkeypatch.setattr(settings, "evolution_url", "http://evolution.teste")
    monkeypatch.setattr(settings, "evolution_api_key", "chave-evolution")
    monkeypatch.setattr(settings, "evolution_instancia", "sindicondo")
    monkeypatch.setattr(settings, "supabase_url", "http://supabase.teste")
    monkeypatch.setattr(settings, "supabase_secret_key", "sb_secret_teste")
    fotos.esquecer()
    yield
    fotos.esquecer()


class Servicos:
    """Faz o papel da Evolution, do Storage e da função bot_anexar_foto."""

    def __init__(self, arquivos: dict[str, bytes]) -> None:
        self.arquivos = arquivos
        self.baixadas: list[str] = []
        self.enviadas: list[tuple[str, str, int]] = []
        self.anexos: list[dict] = []
        self.apagadas: list[str] = []
        self.falha_no_banco = False

    def __call__(self, pedido: httpx.Request) -> httpx.Response:
        url = str(pedido.url)
        if url.startswith("http://evolution.teste/chat/getBase64FromMediaMessage/sindicondo"):
            assert pedido.headers["apikey"] == "chave-evolution"
            message_id = json.loads(pedido.content)["message"]["key"]["id"]
            self.baixadas.append(message_id)
            dados = self.arquivos.get(message_id)
            if dados is None:
                return httpx.Response(404, json={"message": "não achou"})
            return httpx.Response(200, json={"base64": base64.b64encode(dados).decode()})
        if pedido.method == "DELETE" and url.startswith(
            "http://supabase.teste/storage/v1/object/fotos_chamados/"
        ):
            self.apagadas.append(
                url.removeprefix("http://supabase.teste/storage/v1/object/fotos_chamados/")
            )
            return httpx.Response(200, json={"message": "ok"})
        if url.startswith("http://supabase.teste/storage/v1/object/fotos_chamados/"):
            assert pedido.headers["apikey"] == "sb_secret_teste"
            caminho = url.removeprefix("http://supabase.teste/storage/v1/object/fotos_chamados/")
            self.enviadas.append((caminho, pedido.headers["content-type"], len(pedido.content)))
            return httpx.Response(200, json={"Key": f"fotos_chamados/{caminho}"})
        if url == "http://supabase.teste/rest/v1/rpc/bot_anexar_foto":
            if self.falha_no_banco:
                return httpx.Response(
                    400, json={"code": "22023", "message": "O chamado já tem 3 fotos."}
                )
            self.anexos.append(json.loads(pedido.content))
            return httpx.Response(200, json="00000000-0000-0000-0000-0000000000a1")
        raise AssertionError(f"pedido inesperado: {url}")


@pytest.fixture
def servicos(monkeypatch):
    def montar(arquivos: dict[str, bytes]) -> Servicos:
        falso = Servicos(arquivos)
        transporte = httpx.MockTransport(falso)
        monkeypatch.setattr(fotos, "_transporte", transporte)
        monkeypatch.setattr(banco, "_transporte", transporte)
        return falso

    return montar


# --- Tipo real do arquivo ------------------------------------------------------


@pytest.mark.parametrize(
    ("dados", "tipo"),
    [
        (JPEG, "image/jpeg"),
        (PNG, "image/png"),
        (WEBP, "image/webp"),
        (GIF, None),
        (PDF, None),
        (b"", None),
        (b"RIFF0000WAVE", None),
    ],
)
def test_tipo_real_pelos_primeiros_bytes(dados, tipo):
    assert fotos.tipo_real(dados) == tipo


# --- Referências guardadas pelo webhook ----------------------------------------


def test_guardar_e_retirar_na_ordem_sem_repetir():
    fotos.guardar(CELULAR, fotos.FotoRecebida("A"), 100.0)
    fotos.guardar(CELULAR, fotos.FotoRecebida("B"), 101.0)
    fotos.guardar(CELULAR, fotos.FotoRecebida("A"), 102.0)
    assert [f.message_id for f in fotos.retirar(CELULAR)] == ["A", "B"]
    assert fotos.retirar(CELULAR) == []


def test_guardar_ignora_sem_id_e_tem_teto_por_numero():
    fotos.guardar(CELULAR, fotos.FotoRecebida(""), 100.0)
    for n in range(fotos.FOTOS_GUARDADAS_POR_NUMERO + 5):
        fotos.guardar(CELULAR, fotos.FotoRecebida(f"F{n}"), 100.0)
    assert len(fotos.retirar(CELULAR)) == fotos.FOTOS_GUARDADAS_POR_NUMERO


def test_referencias_antigas_saem_da_memoria():
    fotos.guardar("+5511900000001", fotos.FotoRecebida("velha"), 100.0)
    fotos.guardar(CELULAR, fotos.FotoRecebida("nova"), 100.0 + fotos.FOTO_EXPIRA_SEGUNDOS + 1)
    assert "+5511900000001" not in fotos._recebidas
    assert [f.message_id for f in fotos.retirar(CELULAR)] == ["nova"]


# --- Baixar, conferir, enviar e anexar -----------------------------------------


def test_anexa_ate_3_fotos_com_caminho_na_pasta_do_chamado(servicos):
    falso = servicos({"A": JPEG, "B": PNG, "C": WEBP, "D": JPEG})
    lista = [fotos.FotoRecebida(i) for i in "ABCD"]

    assert fotos.anexar(CELULAR, OCORRENCIA, lista) == 3

    assert falso.baixadas == ["A", "B", "C"]
    tipos = [tipo for _, tipo, _ in falso.enviadas]
    assert tipos == ["image/jpeg", "image/png", "image/webp"]
    for (caminho, _, _), anexo in zip(falso.enviadas, falso.anexos, strict=True):
        assert re.fullmatch(rf"{OCORRENCIA}/[0-9a-f-]{{36}}\.(jpg|png|webp)", caminho)
        assert anexo["p_storage_path"] == caminho
        assert anexo["p_ocorrencia_id"] == str(OCORRENCIA)
        assert anexo["p_celular"] == "5511999998888"
    assert [a["p_tamanho_bytes"] for a in falso.anexos] == [len(JPEG), len(PNG), len(WEBP)]


def test_arquivo_que_nao_e_imagem_nao_vai_ao_storage(servicos, caplog):
    falso = servicos({"A": PDF, "B": GIF, "C": JPEG})
    assert fotos.anexar(CELULAR, OCORRENCIA, [fotos.FotoRecebida(i) for i in "ABC"]) == 1
    assert len(falso.enviadas) == 1
    assert "não é JPEG, PNG nem WebP" in caplog.text


def test_foto_declarada_acima_de_5_mb_nem_e_baixada(servicos):
    falso = servicos({"A": JPEG})
    grande = fotos.FotoRecebida("A", tamanho_declarado=fotos.TAMANHO_MAXIMO_BYTES + 1)
    assert fotos.anexar(CELULAR, OCORRENCIA, [grande]) == 0
    assert falso.baixadas == []


def test_foto_acima_de_5_mb_de_verdade_e_recusada(servicos):
    falso = servicos({"A": b"\xff\xd8\xff" + b"0" * fotos.TAMANHO_MAXIMO_BYTES})
    assert fotos.anexar(CELULAR, OCORRENCIA, [fotos.FotoRecebida("A")]) == 0
    assert falso.enviadas == []


def test_base64_invalido_e_recusado(monkeypatch):
    transporte = httpx.MockTransport(lambda _: httpx.Response(200, json={"base64": "@@@"}))
    monkeypatch.setattr(fotos, "_transporte", transporte)
    with pytest.raises(fotos.FotoRecusada):
        fotos.baixar(fotos.FotoRecebida("A"))


def test_uma_foto_que_falha_nao_impede_as_outras(servicos, caplog):
    falso = servicos({"B": JPEG})
    assert (
        fotos.anexar(CELULAR, OCORRENCIA, [fotos.FotoRecebida("A"), fotos.FotoRecebida("B")]) == 1
    )
    assert falso.baixadas == ["A", "B"]
    assert "falha ao anexar foto (HTTPStatusError)" in caplog.text
    assert CELULAR not in caplog.text


def test_recusa_do_banco_nao_derruba_o_bot(servicos):
    falso = servicos({"A": JPEG})
    falso.falha_no_banco = True
    assert fotos.anexar(CELULAR, OCORRENCIA, [fotos.FotoRecebida("A")]) == 0
    # O arquivo que o banco recusou não fica sem dono no bucket.
    assert falso.apagadas == [falso.enviadas[0][0]]


def test_sem_evolution_configurada_nao_baixa(monkeypatch, servicos):
    falso = servicos({"A": JPEG})
    monkeypatch.setattr(settings, "evolution_url", "")
    assert fotos.anexar(CELULAR, OCORRENCIA, [fotos.FotoRecebida("A")]) == 0
    assert falso.baixadas == []


def test_anexar_foto_recusa_celular_invalido():
    with pytest.raises(ferramentas.MoradorNaoAutorizado):
        ferramentas.anexar_foto("abc", OCORRENCIA, "x", "image/jpeg", 10)
