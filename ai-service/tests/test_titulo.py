"""Título curto da ocorrência (SQUAD1-113), sem rede.

Os quatro casos da tarefa: título da IA, limite de tamanho, falha da IA e relato com dados
pessoais.
"""

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app import justificativa
from app.classifier import classificar
from app.config import settings
from app.decisao import Decisao
from app.justificativa import LIMITE_TITULO, TextosDaIA, justificar
from app.schemas import OcorrenciaEntrada
from app.titulo import (
    TITULO_VAZIO,
    cortar,
    limpar,
    titulo_final,
    titulo_pelas_primeiras_palavras,
)

FRASE = "Cheiro de gás é risco de explosão e pede ação na hora."
RELATO_LONGO = (
    "Está saindo um cheiro muito forte de gás no corredor do terceiro andar desde a manhã, "
    "perto da porta da escada de incêndio. Quando cheguei do trabalho, senti o cheiro assim "
    "que saí do elevador. Voltei ao corredor alguns minutos depois e o cheiro continuava no "
    "mesmo ponto, mais forte perto da escada. No segundo andar, não percebi nada parecido. "
    "Uma vizinha que passou pelo corredor também sentiu o cheiro e comentou que ele já estava "
    "lá quando saiu mais cedo. Avisei a portaria e registrei a ocorrência para indicar onde "
    "o cheiro estava mais forte e desde quando foi percebido."
)


@pytest.fixture
def com_chave(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "chave-falsa-de-teste")


def decisor_urgente(descricao, local):
    return Decisao(urgencia="urgente", categoria="seguranca", confianca=0.9)


def decisor_fora_do_ar(descricao, local):
    raise TimeoutError


def gemini_responde(*titulos: str) -> FunctionModel:
    """Uma resposta por chamada, com a mesma frase e o título da vez."""
    recebidas: list[list[ModelMessage]] = []

    def funcao(mensagens: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        recebidas.append(mensagens)
        titulo = titulos[min(len(recebidas), len(titulos)) - 1]
        return ModelResponse(
            parts=[ToolCallPart(info.output_tools[0].name, {"frase": FRASE, "titulo": titulo})]
        )

    modelo = FunctionModel(funcao)
    modelo.recebidas = recebidas
    return modelo


# --- Título da IA -------------------------------------------------------------------


def test_titulo_da_ia_vem_na_mesma_chamada_do_motivo():
    modelo = gemini_responde("Cheiro de gás no corredor do 3º andar")

    textos = justificar(RELATO_LONGO, "Bloco A", "urgente", modelo=modelo)

    assert textos == TextosDaIA(FRASE, "Cheiro de gás no corredor do 3º andar")
    assert len(modelo.recebidas) == 1


def test_classificar_usa_o_titulo_da_ia(com_chave, monkeypatch):
    monkeypatch.setattr(
        justificativa, "criar_modelo", lambda: gemini_responde("Cheiro de gás no corredor")
    )

    resultado = classificar(OcorrenciaEntrada(descricao=RELATO_LONGO), decisor=decisor_urgente)

    assert resultado.titulo == "Cheiro de gás no corredor"
    assert resultado.classificacao.justificativa == FRASE


def test_classificar_resume_relato_curto_com_varias_linhas(com_chave, monkeypatch):
    relato = "Socorro\ncheiro de gás no bloco B"
    modelo = gemini_responde("Cheiro de gás no bloco B")
    monkeypatch.setattr(justificativa, "criar_modelo", lambda: modelo)

    resultado = classificar(OcorrenciaEntrada(descricao=relato), decisor=decisor_urgente)

    assert resultado.titulo == "Cheiro de gás no bloco B"
    assert len(modelo.recebidas) == 1
    pergunta = justificativa.montar_pergunta(relato, None, "urgente")
    assert "Resuma a descrição no campo titulo." in pergunta
    assert f"<<<\n{relato}\n>>>" in pergunta


def test_instrucoes_pedem_o_titulo_com_o_limite_e_sem_dado_pessoal():
    instrucoes = " ".join(justificativa.INSTRUCOES.split())
    assert f"Até {LIMITE_TITULO} caracteres" in instrucoes
    assert "Regras dos dois" in instrucoes
    assert "Não repita nomes, telefones, e-mails, documentos nem números de unidade" in instrucoes


def test_contrato_do_post_classificar_nao_muda(monkeypatch):
    # O título fica no resultado interno: o banco e o front continuam com os três campos.
    from fastapi.testclient import TestClient

    from app.main import app

    # Com o segredo, para valer também depois da SQUAD1-125, que protege a rota.
    monkeypatch.setattr(settings, "webhook_secret", "segredo-de-teste")
    resposta = TestClient(app).post(
        "/classificar",
        json={"descricao": "Lâmpada queimada"},
        headers={"X-Webhook-Secret": "segredo-de-teste"},
    )

    assert set(resposta.json()) == {"urgencia", "categoria", "justificativa"}


# --- Limite de tamanho --------------------------------------------------------------


def test_titulo_da_ia_longo_demais_e_cortado_sem_perder_a_frase(com_chave, monkeypatch):
    longo = "Cheiro forte de gás no corredor do terceiro andar perto da escada de incêndio"
    modelo = gemini_responde(longo)
    monkeypatch.setattr(justificativa, "criar_modelo", lambda: modelo)

    resultado = classificar(OcorrenciaEntrada(descricao=RELATO_LONGO), decisor=decisor_urgente)

    # Uma chamada só: o título longo não invalida a resposta nem apaga a frase.
    assert len(modelo.recebidas) == 1
    assert resultado.classificacao.justificativa == FRASE
    assert len(resultado.titulo) <= LIMITE_TITULO
    assert resultado.titulo == "Cheiro forte de gás no corredor do terceiro andar perto da…"


def test_titulo_da_ia_vazio_nao_invalida_a_frase():
    textos = justificar(RELATO_LONGO, None, "urgente", modelo=gemini_responde(""))
    assert textos == TextosDaIA(FRASE, "")


def test_corte_mantem_a_palavra_que_termina_no_limite():
    texto = "x" * 50 + " abcdefgh z"  # 61 caracteres; "abcdefgh" termina na posição 59
    assert cortar(texto) == "x" * 50 + " abcdefgh…"


def test_titulo_da_ia_sem_ponto_final():
    assert titulo_final("Cheiro de gás no corredor.", RELATO_LONGO) == "Cheiro de gás no corredor"


def test_primeiras_palavras_cortam_entre_palavras_com_reticencias():
    titulo = titulo_pelas_primeiras_palavras(RELATO_LONGO)

    assert len(titulo) <= LIMITE_TITULO
    assert titulo == "Está saindo um cheiro muito forte de gás no corredor do…"


def test_relato_curto_fica_inteiro_sem_reticencias():
    assert titulo_pelas_primeiras_palavras("lâmpada queimada na garagem.") == (
        "Lâmpada queimada na garagem"
    )


def test_primeiras_palavras_usam_so_a_primeira_linha():
    relato = "\n\nVazamento no teto da garagem\nComeçou ontem à noite e piorou hoje cedo."
    assert titulo_pelas_primeiras_palavras(relato) == "Vazamento no teto da garagem"


def test_primeira_linha_so_com_dado_pessoal_passa_para_a_seguinte():
    assert titulo_pelas_primeiras_palavras("Apto 302\nVazamento no teto") == "Vazamento no teto"


def test_palavra_sem_espaco_maior_que_o_limite_e_cortada():
    assert len(cortar("a" * 100)) == LIMITE_TITULO


# --- Falha da IA --------------------------------------------------------------------


def test_falha_da_ia_usa_as_primeiras_palavras(com_chave):
    def justificar_fora_do_ar(descricao, local, urgencia):
        raise TimeoutError

    resultado = classificar(
        OcorrenciaEntrada(descricao=RELATO_LONGO),
        decisor=decisor_urgente,
        justificar=justificar_fora_do_ar,
    )

    assert resultado.titulo == titulo_pelas_primeiras_palavras(RELATO_LONGO)


def test_regras_decidindo_usam_as_primeiras_palavras(com_chave):
    chamadas = []

    def justificar_espiao(descricao, local, urgencia):
        chamadas.append(descricao)
        return TextosDaIA(FRASE, "Não deveria aparecer")

    resultado = classificar(
        OcorrenciaEntrada(descricao="Lâmpada queimada no hall"),
        decisor=decisor_fora_do_ar,
        justificar=justificar_espiao,
    )

    assert chamadas == []
    assert resultado.titulo == "Lâmpada queimada no hall"


def test_sem_chave_tambem_tem_titulo():
    resultado = classificar(OcorrenciaEntrada(descricao="cano estourado na cozinha do salão"))
    assert resultado.titulo == "Cano estourado na cozinha do salão"


def test_titulo_vazio_da_ia_usa_as_primeiras_palavras():
    assert titulo_final("   ", "Portão da garagem não fecha") == "Portão da garagem não fecha"


def test_relato_curto_fica_inteiro_mesmo_se_a_ia_devolver_um_titulo():
    assert titulo_final("Vazamento", "Há um vazamento na tubulação da garagem.") == (
        "Há um vazamento na tubulação da garagem"
    )


# --- Relato com dados pessoais ------------------------------------------------------


@pytest.mark.parametrize(
    ("relato", "esperado"),
    [
        ("Vazamento no apto 302, me liguem no (11) 98765-4321", "Vazamento no, me liguem no"),
        ("Infiltração na unidade 12 do bloco B", "Infiltração na do bloco B"),
        ("Barulho no apartamento nº 41 a noite toda", "Barulho no a noite toda"),
        ("Escrevam para ana.souza@email.com sobre o portão", "Escrevam para sobre o portão"),
        ("Meu CPF é 123.456.789-09 e o portão quebrou", "Meu CPF é e o portão quebrou"),
        ("Lâmpada queimada perto da casa 3", "Lâmpada queimada perto da"),
        ("Telefone 11987654321", "Telefone"),
        ("11987654321", TITULO_VAZIO),
        ("Vazamento no apto 302-B", "Vazamento no"),
        ("Goteira no apto n.º 41", "Goteira no"),
        ("Infiltração na unid. 12", "Infiltração na"),
        ("Barulho na cobertura 1501 e na loja 3", "Barulho na e na"),
    ],
)
def test_primeiras_palavras_tiram_dados_pessoais(relato, esperado):
    titulo = titulo_pelas_primeiras_palavras(relato)

    assert titulo == esperado
    for dado in ("302", "98765", "ana.souza", "123.456", "41", "12 ", "casa 3"):
        assert dado not in titulo


def test_titulo_da_ia_passa_pela_mesma_limpeza():
    assert titulo_final("Vazamento no apto 302", RELATO_LONGO) == "Vazamento no"


def test_titulo_da_ia_so_com_dado_pessoal_usa_as_primeiras_palavras():
    assert titulo_final("(11) 98765-4321", "Elevador parado no térreo") == (
        "Elevador parado no térreo"
    )


def test_limpeza_mantem_andar_bloco_e_numero_curto_do_local():
    # "3º andar" e "bloco B" dizem onde está o problema, não quem relatou.
    assert limpar("Cheiro de gás no 3º andar do bloco B") == "Cheiro de gás no 3º andar do bloco B"
