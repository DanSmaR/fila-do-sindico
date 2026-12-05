"""Embedding da ocorrência (SQUAD1-116), sem rede: dublês do banco e da Gemini.

Os casos da tarefa: registro, conclusão e falha.
"""

import json
import math
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import banco, embedding, pendentes, webhook
from app.banco import DadosDoEmbedding, OcorrenciaParaClassificar
from app.config import settings
from app.embedding import (
    DIMENSOES,
    EmbeddingSemChave,
    atualizar_embedding,
    atualizar_sem_derrubar,
    gerar_com_gemini,
    montar_texto,
    normalizar,
)
from app.main import app

SEGREDO = "segredo-de-teste"
client = TestClient(app)


@pytest.fixture(autouse=True)
def configuracao(monkeypatch):
    monkeypatch.setattr(settings, "webhook_secret", SEGREDO)
    monkeypatch.setattr(settings, "supabase_url", "http://banco.teste")
    monkeypatch.setattr(settings, "supabase_secret_key", "sb_secret_chave-de-teste")


@pytest.fixture
def com_chave(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "chave-falsa-de-teste")


def vetor(valor: float = 1.0) -> list[float]:
    return [valor] * DIMENSOES


class BancoFalso:
    def __init__(self, dados: DadosDoEmbedding | None):
        self.dados = dados
        self.gravados: list[tuple[UUID, list[float], str, bool]] = []

    def buscar_dados_do_embedding(self, _ocorrencia_id):
        return self.dados

    def gravar_embedding(self, ocorrencia_id, vetor_, modelo, com_conclusao):
        self.gravados.append((ocorrencia_id, vetor_, modelo, com_conclusao))


def instalar(monkeypatch, dados: DadosDoEmbedding | None) -> BancoFalso:
    falso = BancoFalso(dados)
    monkeypatch.setattr(
        embedding.banco, "buscar_dados_do_embedding", falso.buscar_dados_do_embedding
    )
    monkeypatch.setattr(embedding.banco, "gravar_embedding", falso.gravar_embedding)
    return falso


def gerador_espiao():
    textos: list[str] = []

    def gerar(texto: str) -> list[float]:
        textos.append(texto)
        return vetor(0.5)

    gerar.textos = textos
    return gerar


# --- Texto ---------------------------------------------------------------------------


def test_texto_ao_registrar_tem_local_e_problema():
    assert montar_texto("Cheiro de gás", "Corredor do 3º andar", None) == (
        "Local: Corredor do 3º andar\nProblema: Cheiro de gás"
    )


def test_texto_sem_local():
    assert montar_texto("Lâmpada queimada", None, None) == "Problema: Lâmpada queimada"


def test_texto_ao_concluir_tem_o_que_foi_feito():
    assert montar_texto("Cheiro de gás", None, "Fechei o registro e chamei a distribuidora.") == (
        "Problema: Cheiro de gás\nO que foi feito: Fechei o registro e chamei a distribuidora."
    )


# --- Registro ------------------------------------------------------------------------


def test_registro_grava_o_embedding_sem_conclusao(monkeypatch):
    falso = instalar(monkeypatch, DadosDoEmbedding("novo", "Cheiro de gás", "Hall", None))
    gerar = gerador_espiao()
    alvo = uuid4()

    assert atualizar_embedding(alvo, gerar) is True

    assert gerar.textos == ["Local: Hall\nProblema: Cheiro de gás"]
    assert falso.gravados == [(alvo, vetor(0.5), "gemini-embedding-001", False)]


def test_em_andamento_com_comentario_antigo_nao_usa_o_comentario(monkeypatch):
    # Reaberta depois de concluída: o comentário volta a valer só na nova conclusão.
    instalar(monkeypatch, DadosDoEmbedding("em_andamento", "Vazamento", None, "Troquei o cano."))
    gerar = gerador_espiao()

    atualizar_embedding(uuid4(), gerar)

    assert "O que foi feito" not in gerar.textos[0]


def test_webhook_gera_o_embedding_depois_da_classificacao(monkeypatch):
    alvo = OcorrenciaParaClassificar(uuid4(), "Lâmpada queimada", "Garagem", False)
    monkeypatch.setattr(webhook.banco, "buscar_ocorrencia", lambda _id: alvo)
    gravadas = []
    monkeypatch.setattr(webhook.banco, "gravar_classificacao", lambda *args: gravadas.append(args))
    chamados = []
    monkeypatch.setattr(webhook, "atualizar_sem_derrubar", chamados.append)

    resposta = client.post(
        "/webhook", json={"id": str(alvo.id)}, headers={"X-Webhook-Secret": SEGREDO}
    )

    assert resposta.status_code == 202
    assert len(gravadas) == 1
    assert chamados == [alvo.id]


def test_classificacao_com_erro_nao_gera_embedding(monkeypatch):
    def falhar(_id):
        raise httpx.ConnectError("banco fora do ar")

    monkeypatch.setattr(webhook.banco, "buscar_ocorrencia", falhar)
    chamados = []
    monkeypatch.setattr(webhook, "atualizar_sem_derrubar", chamados.append)

    client.post("/webhook", json={"id": str(uuid4())}, headers={"X-Webhook-Secret": SEGREDO})

    assert chamados == []


# --- Conclusão -----------------------------------------------------------------------


def test_conclusao_grava_o_embedding_com_o_comentario(monkeypatch):
    falso = instalar(
        monkeypatch,
        DadosDoEmbedding("concluido", "Cheiro de gás", "Hall", "Fechei o registro geral."),
    )
    gerar = gerador_espiao()

    atualizar_embedding(uuid4(), gerar)

    assert gerar.textos == [
        "Local: Hall\nProblema: Cheiro de gás\nO que foi feito: Fechei o registro geral."
    ]
    assert falso.gravados[0][3] is True


def test_concluida_pelo_sindico_sem_comentario_conta_como_conclusao(monkeypatch):
    falso = instalar(monkeypatch, DadosDoEmbedding("concluido", "Portão quebrado", None, None))
    atualizar_embedding(uuid4(), gerador_espiao())
    assert falso.gravados[0][3] is True


def test_rota_embedding_responde_202_e_gera_em_segundo_plano(monkeypatch):
    chamados = []
    monkeypatch.setattr(webhook, "atualizar_sem_derrubar", chamados.append)
    alvo = uuid4()

    resposta = client.post(
        "/embedding",
        json={"id": str(alvo), "descricao": "ignorada"},
        headers={"X-Webhook-Secret": SEGREDO},
    )

    assert resposta.status_code == 202
    assert resposta.content == b""
    assert chamados == [alvo]


@pytest.mark.parametrize("segredo", [None, "outro", ""])
def test_rota_embedding_sem_o_segredo_da_401(monkeypatch, segredo):
    chamados = []
    monkeypatch.setattr(webhook, "atualizar_sem_derrubar", chamados.append)
    cabecalhos = {} if segredo is None else {"X-Webhook-Secret": segredo}

    resposta = client.post("/embedding", json={"id": str(uuid4())}, headers=cabecalhos)

    assert resposta.status_code == 401
    assert chamados == []


# --- Falha ---------------------------------------------------------------------------


def test_ocorrencia_inexistente_nao_grava(monkeypatch):
    falso = instalar(monkeypatch, None)
    assert atualizar_embedding(uuid4(), gerador_espiao()) is False
    assert falso.gravados == []


def test_falha_da_gemini_sobe_e_nao_grava(monkeypatch):
    falso = instalar(monkeypatch, DadosDoEmbedding("novo", "Vazamento", None, None))

    def falhar(_texto):
        raise TimeoutError

    with pytest.raises(TimeoutError):
        atualizar_embedding(uuid4(), falhar)
    assert falso.gravados == []


def test_em_segundo_plano_a_falha_fica_no_log_e_nao_derruba(monkeypatch, com_chave, caplog):
    def falhar(_id):
        raise httpx.ConnectError("banco fora do ar")

    monkeypatch.setattr(embedding, "atualizar_embedding", falhar)

    atualizar_sem_derrubar(uuid4())  # não levanta

    assert "Falha no embedding" in caplog.text


def test_sem_chave_nem_tenta(monkeypatch):
    def nao_chamar(_id):
        raise AssertionError("não deveria chamar")

    monkeypatch.setattr(embedding, "atualizar_embedding", nao_chamar)
    atualizar_sem_derrubar(uuid4())
    with pytest.raises(EmbeddingSemChave):
        gerar_com_gemini("texto")


# --- Gemini --------------------------------------------------------------------------


class ClienteFalso:
    def __init__(self, valores: list[float]):
        self.chamadas: list[dict] = []
        self.models = SimpleNamespace(embed_content=self._embed)
        self.valores = valores

    def _embed(self, **kwargs):
        self.chamadas.append(kwargs)
        return SimpleNamespace(embeddings=[SimpleNamespace(values=self.valores)])


def test_gemini_pede_768_dimensoes_e_devolve_vetor_normalizado(monkeypatch, com_chave):
    falso = ClienteFalso(vetor(3.0))
    monkeypatch.setattr(embedding, "_cliente", lambda _chave: falso)

    resultado = gerar_com_gemini("Problema: vazamento")

    chamada = falso.chamadas[0]
    assert chamada["model"] == "gemini-embedding-001"
    assert chamada["contents"] == "Problema: vazamento"
    assert chamada["config"].output_dimensionality == DIMENSOES
    assert chamada["config"].task_type == "SEMANTIC_SIMILARITY"
    assert len(resultado) == DIMENSOES
    assert math.isclose(math.sqrt(sum(v * v for v in resultado)), 1.0)


def test_gemini_com_tamanho_errado_levanta_erro(monkeypatch, com_chave):
    monkeypatch.setattr(embedding, "_cliente", lambda _chave: ClienteFalso([1.0] * 10))
    with pytest.raises(ValueError, match="10 dimensões"):
        gerar_com_gemini("texto")


def test_vetor_zerado_levanta_erro():
    with pytest.raises(ValueError):
        normalizar([0.0] * DIMENSOES)


# --- Classificar pendentes -----------------------------------------------------------


def test_pendentes_geram_os_embeddings_que_faltam(monkeypatch, com_chave):
    ids = [uuid4(), uuid4(), uuid4()]
    monkeypatch.setattr(pendentes.banco, "listar_pendentes", lambda _limite: [])
    pedidos = []
    monkeypatch.setattr(
        pendentes.banco, "listar_sem_embedding", lambda limite: pedidos.append(limite) or ids
    )
    feitos = []

    def atualizar(ocorrencia_id):
        if ocorrencia_id == ids[1]:
            raise TimeoutError  # uma falha não para as outras
        feitos.append(ocorrencia_id)

    monkeypatch.setattr(pendentes, "atualizar_embedding", atualizar)

    pendentes.classificar_pendentes()

    assert pedidos == [pendentes.LIMITE_POR_CHAMADA]
    assert feitos == [ids[0], ids[2]]


def test_pendentes_sem_chave_nao_listam_embeddings(monkeypatch):
    monkeypatch.setattr(pendentes.banco, "listar_pendentes", lambda _limite: [])

    def nao_listar(_limite):
        raise AssertionError("não deveria listar")

    monkeypatch.setattr(pendentes.banco, "listar_sem_embedding", nao_listar)
    pendentes.classificar_pendentes()


def test_pendentes_com_erro_ao_listar_embeddings_nao_derruba(monkeypatch, com_chave):
    monkeypatch.setattr(pendentes.banco, "listar_pendentes", lambda _limite: [])

    def falhar(_limite):
        raise httpx.ConnectError("banco fora do ar")

    monkeypatch.setattr(pendentes.banco, "listar_sem_embedding", falhar)
    pendentes.classificar_pendentes()  # não levanta


# --- Cliente do banco ----------------------------------------------------------------


@pytest.fixture
def pedidos(monkeypatch):
    recebidos: list[httpx.Request] = []
    respostas: list[httpx.Response] = []

    def transporte(pedido: httpx.Request) -> httpx.Response:
        recebidos.append(pedido)
        return respostas.pop(0)

    monkeypatch.setattr(banco, "_transporte", httpx.MockTransport(transporte))
    return recebidos, respostas


def test_buscar_dados_do_embedding(pedidos):
    recebidos, respostas = pedidos
    corpo = {"status": "concluido", "descricao": "Gás", "local": None, "comentario": "Feito."}
    respostas.append(httpx.Response(200, json=corpo))
    alvo = uuid4()

    assert banco.buscar_dados_do_embedding(alvo) == DadosDoEmbedding(
        "concluido", "Gás", None, "Feito."
    )
    assert recebidos[0].url.path == "/rest/v1/rpc/dados_do_embedding"
    assert json.loads(recebidos[0].read()) == {"p_ocorrencia_id": str(alvo)}


def test_buscar_dados_de_ocorrencia_inexistente(pedidos):
    _, respostas = pedidos
    respostas.append(httpx.Response(200, content=b"null"))
    assert banco.buscar_dados_do_embedding(uuid4()) is None


def test_gravar_embedding_manda_o_vetor_e_a_conclusao(pedidos):
    recebidos, respostas = pedidos
    respostas.append(httpx.Response(204))
    alvo = uuid4()

    banco.gravar_embedding(alvo, [0.1, 0.2], "gemini-embedding-001", True)

    assert recebidos[0].url.path == "/rest/v1/rpc/gravar_embedding_ocorrencia"
    assert json.loads(recebidos[0].read()) == {
        "p_ocorrencia_id": str(alvo),
        "p_embedding": [0.1, 0.2],
        "p_modelo": "gemini-embedding-001",
        "p_com_conclusao": True,
    }


def test_listar_sem_embedding(pedidos):
    recebidos, respostas = pedidos
    ids = [uuid4(), uuid4()]
    respostas.append(httpx.Response(200, json=[str(i) for i in ids]))

    assert banco.listar_sem_embedding(20) == ids
    assert json.loads(recebidos[0].read()) == {"p_limite": 20}


def test_erro_do_banco_ao_gravar_levanta(pedidos):
    _, respostas = pedidos
    respostas.append(httpx.Response(400, json={"message": "dimensão errada"}))
    with pytest.raises(httpx.HTTPStatusError):
        banco.gravar_embedding(uuid4(), [0.1], "m", False)


# --- Dados pessoais e diagnóstico (revisão) ------------------------------------------


def test_comentario_vai_para_a_gemini_sem_telefone_email_e_unidade():
    texto = montar_texto(
        "Vazamento",
        None,
        "Liguei pro morador do apto 302 no (11) 98765-4321 e mandei para ana@exemplo.com.",
    )
    assert "302" not in texto and "98765" not in texto and "ana@" not in texto
    assert texto.endswith(
        "O que foi feito: Liguei pro morador do [removido] no [removido] e mandei para [removido]"
    )


def test_relato_e_local_nao_mudam():
    # Já são o que a classificação manda; a limpeza vale só para o comentário.
    assert montar_texto("Vazamento no apto 302", "Bloco B", None) == (
        "Local: Bloco B\nProblema: Vazamento no apto 302"
    )


def test_log_da_falha_mostra_o_codigo_http(monkeypatch, com_chave, caplog):
    pedido = httpx.Request("POST", "http://banco.teste/rest/v1/rpc/gravar_embedding_ocorrencia")

    def falhar(_id):
        raise httpx.HTTPStatusError(
            "erro", request=pedido, response=httpx.Response(404, request=pedido)
        )

    monkeypatch.setattr(embedding, "atualizar_embedding", falhar)

    atualizar_sem_derrubar(uuid4())

    assert "HTTPStatusError 404" in caplog.text


def test_falha_ao_listar_as_pendentes_nao_impede_os_embeddings(monkeypatch, com_chave):
    def falhar(_limite):
        raise httpx.ConnectError("banco fora do ar")

    monkeypatch.setattr(pendentes.banco, "listar_pendentes", falhar)
    alvo = uuid4()
    monkeypatch.setattr(pendentes.banco, "listar_sem_embedding", lambda _limite: [alvo])
    feitos = []
    monkeypatch.setattr(pendentes, "atualizar_embedding", feitos.append)

    pendentes.classificar_pendentes()

    assert feitos == [alvo]
