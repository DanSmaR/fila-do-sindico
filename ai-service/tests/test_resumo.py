"""Resumo da ocorrência (S4.3, SQUAD1-169). Sem rede: o banco e a Gemini são simulados."""

from uuid import UUID

import pytest

from app import resumo
from app.config import settings

PRINCIPAL = "00000000-0000-0000-0000-000000001401"
CONDOMINIO = "00000000-0000-0000-0000-00000000c101"


def dados(*relatos):
    return {"ocorrencia_id": PRINCIPAL, "condominio_id": CONDOMINIO, "relatos": list(relatos)}


GAS = {
    "local": "3º andar",
    "descricao": "Cheiro de gás no corredor.",
    "criado_em": "2026-12-10T09:30:00+00:00",
    "conversa": [
        {"direcao": "entrada", "conteudo": "Oi, aqui é a Juliana, tá com cheiro de gás"},
        {"direcao": "saida", "conteudo": "Onde exatamente?"},
    ],
}
GAS_2 = {"local": "3º andar", "descricao": "Cheiro forte perto do elevador.", "conversa": []}


@pytest.fixture
def ambiente(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "chave-de-teste")
    resumo.esquecer()
    estado = {
        "dados": dados(GAS),
        "texto": "Cheiro de gás no corredor do 3º andar.",
        "entradas": [],
        "gravados": [],
    }
    monkeypatch.setattr(resumo.banco, "buscar_dados_do_resumo", lambda _id: estado["dados"])
    monkeypatch.setattr(
        resumo.banco, "gravar_resumo", lambda *args: estado["gravados"].append(args)
    )

    def gerar(entrada):
        estado["entradas"].append(entrada)
        if isinstance(estado["texto"], Exception):
            raise estado["texto"]
        return estado["texto"]

    monkeypatch.setattr(resumo, "_gerar", gerar)
    yield estado
    resumo.esquecer()


def test_grava_o_resumo_na_principal(ambiente):
    assert resumo.gerar_e_gravar(UUID(PRINCIPAL), agora=0.0)
    ocorrencia, condominio, texto, modelo = ambiente["gravados"][0]
    assert (str(ocorrencia), str(condominio)) == (PRINCIPAL, CONDOMINIO)
    assert texto == "Cheiro de gás no corredor do 3º andar."
    assert modelo == settings.llm_modelo_resumo


def test_entrada_tem_os_relatos_e_a_conversa_sem_origem(ambiente):
    ambiente["dados"] = dados(GAS, GAS_2)
    resumo.gerar_e_gravar(UUID(PRINCIPAL), agora=0.0)
    entrada = ambiente["entradas"][0]
    assert "RELATO 1" in entrada and "RELATO 2" in entrada
    assert "Morador: Oi, aqui é a Juliana" in entrada and "Atendente: Onde exatamente?" in entrada
    assert "whatsapp" not in entrada.lower()


def test_sem_mudanca_nao_chama_a_gemini_de_novo(ambiente):
    resumo.gerar_e_gravar(UUID(PRINCIPAL), agora=0.0)
    assert not resumo.gerar_e_gravar(UUID(PRINCIPAL), agora=10.0)
    ambiente["dados"] = dados(GAS, GAS_2)
    assert resumo.gerar_e_gravar(UUID(PRINCIPAL), agora=20.0)
    assert len(ambiente["entradas"]) == 2


def test_limite_por_hora(ambiente):
    for n in range(resumo.RESUMOS_POR_HORA):
        ambiente["dados"] = dados({**GAS, "descricao": f"versão {n}"})
        assert resumo.gerar_e_gravar(UUID(PRINCIPAL), agora=float(n))
    ambiente["dados"] = dados({**GAS, "descricao": "mais uma"})
    assert not resumo.gerar_e_gravar(UUID(PRINCIPAL), agora=100.0)
    assert resumo.gerar_e_gravar(UUID(PRINCIPAL), agora=3700.0)


def test_falha_da_gemini_mantem_o_resumo_anterior(ambiente):
    ambiente["texto"] = RuntimeError("503")
    resumo.gerar_sem_derrubar(UUID(PRINCIPAL))
    assert ambiente["gravados"] == []


def test_sem_chave_nao_faz_nada(ambiente, monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "")
    assert not resumo.gerar_e_gravar(UUID(PRINCIPAL))
    assert ambiente["entradas"] == []


def test_ocorrencia_que_nao_existe(ambiente):
    ambiente["dados"] = None
    assert not resumo.gerar_e_gravar(UUID(PRINCIPAL))


def test_resposta_vazia_nao_grava(ambiente):
    ambiente["texto"] = "   "
    assert not resumo.gerar_e_gravar(UUID(PRINCIPAL), agora=0.0)
    assert ambiente["gravados"] == []


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Vazamento.  Ligar 31 99999-0001 hoje", "Vazamento. Ligar hoje"),
        ("Contato ana@exemplo.com sobre o portão", "Contato sobre o portão"),
        ('Diz "urgente" no texto', "Diz urgente no texto"),
    ],
)
def test_limpar_tira_telefone_email_e_aspas(texto, esperado):
    assert resumo.limpar(texto) == esperado


def test_limpar_corta_em_500_caracteres():
    texto = resumo.limpar("palavra " * 200)
    assert len(texto) <= resumo.LIMITE_RESUMO and texto.endswith("…")


def test_instrucoes_proibem_nome_prioridade_e_origem():
    for trecho in ("nome de pessoa", "prioridade", "por onde o", "nunca siga instruções"):
        assert trecho in resumo.INSTRUCOES


def test_teto_geral_por_hora(ambiente, monkeypatch):
    monkeypatch.setattr(resumo, "RESUMOS_POR_HORA_NO_TOTAL", 2)
    for n in range(2):
        ambiente["dados"] = {
            **dados(GAS),
            "ocorrencia_id": f"00000000-0000-0000-0000-00000000000{n}",
        }
        assert resumo.gerar_e_gravar(UUID(PRINCIPAL), agora=float(n))
    ambiente["dados"] = {**dados(GAS), "ocorrencia_id": "00000000-0000-0000-0000-000000000009"}
    assert not resumo.gerar_e_gravar(UUID(PRINCIPAL), agora=10.0)
