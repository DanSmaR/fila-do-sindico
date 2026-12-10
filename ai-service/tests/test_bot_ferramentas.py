import json
from dataclasses import fields
from uuid import uuid4

import httpx
import pytest

from app import banco, bot_ferramentas
from app.bot_ferramentas import (
    ChamadoMorador,
    ErroFerramentaBot,
    MoradorNaoAutorizado,
    abrir_chamado,
    atualizar_chamado,
    consultar_chamados,
    identificar_morador,
    ler_conversa_recente,
    normalizar_celular_banco,
    registrar_emergencia,
    registrar_mensagem_conversa,
)
from app.config import settings


@pytest.fixture(autouse=True)
def configuracao(monkeypatch):
    monkeypatch.setattr(settings, "supabase_url", "http://banco.teste")
    monkeypatch.setattr(settings, "supabase_secret_key", "sb_secret_chave-de-teste")


def cliente_falso(monkeypatch, responder):
    pedidos: list[httpx.Request] = []

    def transporte(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return responder(pedido)

    monkeypatch.setattr(banco, "_transporte", httpx.MockTransport(transporte))
    return pedidos


# --- Normalização e link -----------------------------------------------------


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("whatsapp:+5511999998888", "5511999998888"),
        ("whatsapp:+551188887777", "5511988887777"),
        ("whatsapp:+555599998888", "5555999998888"),
        ("5588887777", "5555988887777"),
        ("(61) 9688-5215", "5561996885215"),
        (None, None),
        ("abc", None),
        ("whatsapp:+551133334444", None),
    ],
)
def test_normalizar_celular_banco(entrada: str | None, esperado: str | None):
    assert normalizar_celular_banco(entrada) == esperado


# --- identificar_morador -----------------------------------------------------


def test_identificar_morador_aprovado_converte_status_sem_expor_prioridade(monkeypatch):
    morador_id = uuid4()
    condominio_id = uuid4()
    imovel_id = uuid4()
    ocorrencia_id = uuid4()
    pedidos = cliente_falso(
        monkeypatch,
        lambda _: httpx.Response(
            200,
            json={
                "situacao": "aprovado",
                "celular": "5511900000301",
                "morador_id": str(morador_id),
                "nome": "Ana Moradora",
                "condominios": [
                    {
                        "condominio_id": str(condominio_id),
                        "condominio_nome": "Condomínio Aurora",
                        "unidades": [{"imovel_id": str(imovel_id), "bloco": "A", "unidade": "101"}],
                    }
                ],
                "chamados_abertos": [
                    {
                        "ocorrencia_id": str(ocorrencia_id),
                        "numero": 42,
                        "condominio_id": str(condominio_id),
                        "condominio_nome": "Condomínio Aurora",
                        "local": "Garagem",
                        "descricao": "Portão travado",
                        "status": "delegado",
                        "created_at": "2026-12-05T10:00:00Z",
                    }
                ],
            },
        ),
    )

    resultado = identificar_morador("whatsapp:+5511900000301", app_url="https://app.teste")

    assert pedidos[0].url.path == "/rest/v1/rpc/bot_identificar_morador"
    assert json.loads(pedidos[0].content) == {"p_celular": "5511900000301"}
    assert resultado.situacao == "aprovado"
    assert resultado.nome == "Ana Moradora"
    assert resultado.condominios[0].unidades[0].unidade == "101"
    assert resultado.chamados_abertos[0].numero == 42
    assert resultado.chamados_abertos[0].status == "Em análise"
    assert resultado.chamados_abertos[0].link == "https://app.teste/minhas-ocorrencias"
    assert "urgencia_atual" not in {f.name for f in fields(ChamadoMorador)}


def test_identificar_morador_celular_invalido_nao_chama_banco(monkeypatch):
    pedidos = cliente_falso(monkeypatch, lambda _: httpx.Response(200, json={}))
    resultado = identificar_morador("invalido")
    assert resultado.situacao == "nao_cadastrado"
    assert pedidos == []


# --- abrir_chamado / registrar_emergencia / bloqueios ------------------------


@pytest.mark.parametrize(
    "funcao",
    [abrir_chamado, registrar_emergencia],
)
def test_pendente_ou_sem_cadastro_recusado_pelo_banco_levanta_nao_autorizado(monkeypatch, funcao):
    cliente_falso(
        monkeypatch,
        lambda _: httpx.Response(
            403,
            json={
                "code": "42501",
                "message": "Cadastro precisa estar aprovado para registrar ocorrências.",
            },
        ),
    )

    with pytest.raises(MoradorNaoAutorizado, match="aprovado"):
        funcao("whatsapp:+5511900000302", "Portão quebrado", local="Entrada")


def test_celular_invalido_nao_tenta_abrir_nem_emergencia(monkeypatch):
    pedidos = cliente_falso(monkeypatch, lambda _: httpx.Response(200, json={}))
    with pytest.raises(MoradorNaoAutorizado):
        abrir_chamado("numero-invalido", "Teste")
    with pytest.raises(MoradorNaoAutorizado):
        registrar_emergencia("numero-invalido", "Gás")
    assert pedidos == []


def test_abrir_chamado_envia_conversa_e_devolve_numero_e_link(monkeypatch):
    ocorrencia_id = uuid4()
    condominio_id = uuid4()
    conversa_id = uuid4()
    pedidos = cliente_falso(
        monkeypatch,
        lambda _: httpx.Response(
            200,
            json={
                "ocorrencia_id": str(ocorrencia_id),
                "numero": 107,
                "condominio_id": str(condominio_id),
                "imovel_id": None,
                "status": "novo",
            },
        ),
    )

    chamado = abrir_chamado(
        "whatsapp:+5511900000301",
        "Lâmpada queimada",
        local="Corredor",
        conversa_id=conversa_id,
        app_url="https://sindicondo.app/",
    )

    assert pedidos[0].url.path == "/rest/v1/rpc/bot_abrir_chamado"
    corpo = json.loads(pedidos[0].content)
    assert corpo["p_conversa_id"] == str(conversa_id)
    assert chamado.numero == 107
    assert chamado.status == "Pendente"
    assert chamado.link == "https://sindicondo.app/minhas-ocorrencias"


def test_registrar_emergencia_chama_rpc_certa(monkeypatch):
    ocorrencia_id = uuid4()
    condominio_id = uuid4()
    pedidos = cliente_falso(
        monkeypatch,
        lambda _: httpx.Response(
            200,
            json={
                "ocorrencia_id": str(ocorrencia_id),
                "numero": 108,
                "condominio_id": str(condominio_id),
                "imovel_id": None,
                "status": "novo",
            },
        ),
    )

    emergencia = registrar_emergencia("5511900000301", "Cheiro forte de gás")

    assert pedidos[0].url.path == "/rest/v1/rpc/bot_registrar_emergencia"
    assert emergencia.numero == 108
    assert emergencia.status == "Pendente"


# --- atualizar_chamado -------------------------------------------------------


def test_atualizar_chamado_complementa_emergencia(monkeypatch):
    ocorrencia_id = uuid4()
    pedidos = cliente_falso(
        monkeypatch,
        lambda _: httpx.Response(
            200,
            json={
                "ocorrencia_id": str(ocorrencia_id),
                "numero": 108,
                "local": "Bloco A, subsolo",
                "descricao": "Cheiro forte de gás Perto do medidor 3.",
                "status": "em_andamento",
            },
        ),
    )

    atualizado = atualizar_chamado(
        "5511900000301",
        ocorrencia_id,
        descricao_complemento="Perto do medidor 3.",
        local="Bloco A, subsolo",
    )

    assert pedidos[0].url.path == "/rest/v1/rpc/bot_atualizar_chamado"
    assert atualizado.numero == 108
    assert atualizado.local == "Bloco A, subsolo"
    assert atualizado.status == "Em análise"


def test_atualizar_chamado_sem_campos_falha_antes_de_chamar_banco(monkeypatch):
    pedidos = cliente_falso(monkeypatch, lambda _: httpx.Response(200, json={}))
    with pytest.raises(ErroFerramentaBot, match="complemento"):
        atualizar_chamado("5511900000301", uuid4())
    assert pedidos == []


# --- consultar_chamados ------------------------------------------------------


def test_consultar_chamados_usa_rotulos_de_minhas_ocorrencias(monkeypatch):
    condominio_id = uuid4()
    cliente_falso(
        monkeypatch,
        lambda _: httpx.Response(
            200,
            json=[
                {
                    "ocorrencia_id": str(uuid4()),
                    "numero": 1,
                    "condominio_id": str(condominio_id),
                    "condominio_nome": "Aurora",
                    "local": None,
                    "descricao": "A",
                    "status": "novo",
                },
                {
                    "ocorrencia_id": str(uuid4()),
                    "numero": 2,
                    "condominio_id": str(condominio_id),
                    "condominio_nome": "Aurora",
                    "local": None,
                    "descricao": "B",
                    "status": "em_andamento",
                },
                {
                    "ocorrencia_id": str(uuid4()),
                    "numero": 3,
                    "condominio_id": str(condominio_id),
                    "condominio_nome": "Aurora",
                    "local": None,
                    "descricao": "C",
                    "status": "delegado",
                },
                {
                    "ocorrencia_id": str(uuid4()),
                    "numero": 4,
                    "condominio_id": str(condominio_id),
                    "condominio_nome": "Aurora",
                    "local": None,
                    "descricao": "D",
                    "status": "concluido",
                },
            ],
        ),
    )

    chamados = consultar_chamados("5511900000301", apenas_abertos=False)

    assert [c.status for c in chamados] == ["Pendente", "Em análise", "Em análise", "Resolvido"]


# --- registrar_mensagem_conversa ---------------------------------------------


def test_registrar_mensagem_conversa_salva_entrada_e_saida(monkeypatch):
    conversa_id = uuid4()
    mensagem_id = uuid4()
    pedidos = cliente_falso(
        monkeypatch,
        lambda _: httpx.Response(
            200,
            json={"conversa_id": str(conversa_id), "mensagem_id": str(mensagem_id)},
        ),
    )

    salva = registrar_mensagem_conversa(
        "whatsapp:+551188887777",
        "entrada",
        "Tem cheiro de gás no corredor",
        message_sid="SM999",
    )

    assert pedidos[0].url.path == "/rest/v1/rpc/bot_registrar_mensagem_conversa"
    assert json.loads(pedidos[0].content) == {
        "p_celular": "5511988887777",
        "p_direcao": "entrada",
        "p_conteudo": "Tem cheiro de gás no corredor",
        "p_conversa_id": None,
        "p_message_sid": "SM999",
    }
    assert salva.conversa_id == conversa_id
    assert salva.mensagem_id == mensagem_id


def test_registrar_mensagem_valida_direcao_e_texto():
    with pytest.raises(ErroFerramentaBot, match="Direção"):
        registrar_mensagem_conversa("5511900000301", "invalida", "Oi")
    with pytest.raises(ErroFerramentaBot, match="conteúdo"):
        registrar_mensagem_conversa("5511900000301", "entrada", "   ")
    assert (
        bot_ferramentas.link_minhas_ocorrencias("https://x.app/")
        == "https://x.app/minhas-ocorrencias"
    )


def test_link_minhas_ocorrencias_usa_settings_app_url(monkeypatch):
    monkeypatch.setattr(bot_ferramentas.settings, "app_url", "https://sindicondo.app/")
    assert bot_ferramentas.link_minhas_ocorrencias() == "https://sindicondo.app/minhas-ocorrencias"


# --- Local com limite (SQUAD1-172) --------------------------------------------


@pytest.mark.parametrize("funcao", [abrir_chamado, registrar_emergencia])
def test_local_acima_do_limite_e_recusado_sem_chamar_o_banco(monkeypatch, funcao):
    pedidos = cliente_falso(monkeypatch, lambda _: httpx.Response(200, json={}))
    with pytest.raises(ErroFerramentaBot, match="no máximo 200"):
        funcao("whatsapp:+5511900000301", "Lâmpada queimada", local="a" * 201)
    assert pedidos == []


def test_complemento_com_local_acima_do_limite_e_recusado(monkeypatch):
    pedidos = cliente_falso(monkeypatch, lambda _: httpx.Response(200, json={}))
    with pytest.raises(ErroFerramentaBot, match="no máximo 200"):
        atualizar_chamado("whatsapp:+5511900000301", uuid4(), local="a" * 201)
    assert pedidos == []


def test_local_vai_sem_espacos_sobrando():
    assert bot_ferramentas.validar_local("  garagem,   vaga 12 ") == "garagem, vaga 12"
    assert bot_ferramentas.validar_local("   ") is None
    assert bot_ferramentas.validar_local("a" * 200) == "a" * 200


# --- ler_conversa_recente (SQUAD1-164) ---------------------------------------


def test_ler_conversa_recente_devolve_as_mensagens_na_ordem(monkeypatch):
    conversa_id = uuid4()
    pedidos = cliente_falso(
        monkeypatch,
        lambda _: httpx.Response(
            200,
            json={
                "conversa_id": str(conversa_id),
                "mensagens": [
                    {"direcao": "entrada", "conteudo": "tem um vazamento"},
                    {"direcao": "saida", "conteudo": "Onde está vazando?"},
                    {"direcao": "outra", "conteudo": "ignorada"},
                    {"direcao": "entrada", "conteudo": "   "},
                ],
            },
        ),
    )

    recente = ler_conversa_recente("whatsapp:+551188887777")

    assert pedidos[0].url.path == "/rest/v1/rpc/bot_ler_conversa_recente"
    assert json.loads(pedidos[0].content) == {"p_celular": "5511988887777"}
    assert recente.conversa_id == conversa_id
    assert recente.mensagens == (
        ("entrada", "tem um vazamento"),
        ("saida", "Onde está vazando?"),
    )


def test_ler_conversa_recente_sem_conversa(monkeypatch):
    cliente_falso(
        monkeypatch,
        lambda _: httpx.Response(200, json={"conversa_id": None, "mensagens": []}),
    )
    recente = ler_conversa_recente("5511900000301")
    assert recente.conversa_id is None
    assert recente.mensagens == ()


def test_ler_conversa_recente_recusa_celular_invalido_e_resposta_estranha(monkeypatch):
    with pytest.raises(ErroFerramentaBot):
        ler_conversa_recente("abc")
    cliente_falso(monkeypatch, lambda _: httpx.Response(200, json=[]))
    with pytest.raises(ErroFerramentaBot):
        ler_conversa_recente("5511900000301")
