"""Testes do envio de aviso ao morador pela Evolution API (SQUAD1-130), sem rede."""

import json
from dataclasses import replace
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import alerta, aviso_morador, banco
from app.alerta import (
    INTERVALO_SEGUNDOS,
    LIMITE_POR_DIA,
    EvolutionNaoConfigurada,
    NumeroSemWhatsApp,
)
from app.aviso_morador import (
    TITULO_PADRAO,
    montar_mensagem,
    processar_aviso_morador,
    processar_sem_derrubar,
)
from app.banco import DadosDoAvisoMorador
from app.config import settings
from app.main import app

SEGREDO = "segredo-de-teste"
OCORRENCIA = UUID("00000000-0000-0000-0000-0000000000bb")
client = TestClient(app)


@pytest.fixture(autouse=True)
def configuracao(monkeypatch):
    monkeypatch.setattr(settings, "webhook_secret", SEGREDO)
    monkeypatch.setattr(settings, "supabase_url", "http://banco.teste")
    monkeypatch.setattr(settings, "supabase_secret_key", "sb_secret_chave-de-teste")
    monkeypatch.setattr(settings, "app_url", "https://sindicondo.teste/")
    monkeypatch.setattr(settings, "alerta_enviar", False)
    monkeypatch.setattr(settings, "evolution_url", "https://evolution.teste/")
    monkeypatch.setattr(settings, "evolution_api_key", "chave-de-teste")
    monkeypatch.setattr(settings, "evolution_instancia", "sindicondo")
    monkeypatch.setattr(alerta, "_ultimo_envio", 0.0)


@pytest.fixture
def na_prod(monkeypatch):
    monkeypatch.setattr(settings, "alerta_enviar", True)


def dados(**mudancas) -> DadosDoAvisoMorador:
    base = dict(
        situacao="pendente",
        tipo="encaminhada",
        ocorrencia_id=OCORRENCIA,
        nome_condominio="Edifício Jacarandá",
        titulo="Vazamento na garagem",
        celular="5511900000303",
        mensagens_hoje=0,
    )
    base.update(mudancas)
    return DadosDoAvisoMorador(**base)


class BancoFalso:
    """Simula os contratos de avisos_morador no Supabase."""

    def __init__(self, dados_: DadosDoAvisoMorador | None):
        self.dados = dados_
        self.situacao = dados_.situacao if dados_ else None
        self.registros: list[tuple[UUID, str, str, int]] = []
        self.reservas: list[int] = []

    def buscar_dados_do_aviso_morador(self, _id):
        if self.dados is None:
            return None
        return replace(self.dados, situacao=self.situacao)

    def reservar_aviso_morador(self, _id, mensagens, limite):
        if self.situacao != "pendente":
            return "ocupado"
        if self.dados.mensagens_hoje + mensagens > limite:
            self.situacao = "falha"
            return "limite"
        self.situacao = "enviando"
        self.reservas.append(mensagens)
        return "ok"

    def registrar_aviso_morador(self, aviso_id, situacao, detalhe, mensagens):
        self.situacao = situacao
        self.registros.append((aviso_id, situacao, detalhe, mensagens))


def instalar_banco(monkeypatch, dados_: DadosDoAvisoMorador | None) -> BancoFalso:
    falso = BancoFalso(dados_)
    monkeypatch.setattr(
        aviso_morador.banco, "buscar_dados_do_aviso_morador", falso.buscar_dados_do_aviso_morador
    )
    monkeypatch.setattr(aviso_morador.banco, "reservar_aviso_morador", falso.reservar_aviso_morador)
    monkeypatch.setattr(
        aviso_morador.banco, "registrar_aviso_morador", falso.registrar_aviso_morador
    )
    return falso


class RelogioFalso:
    def __init__(self, inicio: float = 100.0):
        self.agora = inicio
        self.dormidas: list[float] = []

    def __call__(self) -> float:
        return self.agora

    def dormir(self, segundos: float) -> None:
        self.dormidas.append(segundos)
        self.agora += segundos


# --- Rota HTTP ---------------------------------------------------------------


def test_rota_sem_segredo_ou_segredo_invalido_da_401(monkeypatch):
    falso = instalar_banco(monkeypatch, dados())
    assert client.post("/aviso-morador", json={"id": str(uuid4())}).status_code == 401
    assert (
        client.post(
            "/aviso-morador",
            json={"id": str(uuid4())},
            headers={"X-Webhook-Secret": "errado"},
        ).status_code
        == 401
    )
    monkeypatch.setattr(settings, "webhook_secret", "")
    assert (
        client.post(
            "/aviso-morador",
            json={"id": str(uuid4())},
            headers={"X-Webhook-Secret": ""},
        ).status_code
        == 401
    )
    assert falso.registros == []


def test_rota_responde_202_sem_corpo_e_processa_em_segundo_plano(monkeypatch):
    falso = instalar_banco(monkeypatch, dados())
    alvo = uuid4()

    resposta = client.post(
        "/aviso-morador",
        json={"id": str(alvo)},
        headers={"X-Webhook-Secret": SEGREDO},
    )

    assert resposta.status_code == 202
    assert resposta.content == b""
    assert falso.registros == [(alvo, "simulado", "Simulado fora da prod: 1 destinatário.", 0)]


# --- Montagem e privacidade da mensagem --------------------------------------


def test_montar_mensagem_encaminhada():
    texto = montar_mensagem(dados(tipo="encaminhada"))
    assert texto == (
        "*Sindicondo · Edifício Jacarandá*\n"
        "Vazamento na garagem\n"
        "Seu chamado foi encaminhado para a equipe do condomínio.\n"
        "Ver em Minhas ocorrências: https://sindicondo.teste/minhas-ocorrencias"
    )


def test_montar_mensagem_concluida():
    texto = montar_mensagem(dados(tipo="concluida"))
    assert texto == (
        "*Sindicondo · Edifício Jacarandá*\n"
        "Vazamento na garagem\n"
        "Seu chamado foi concluído. Se o problema continuar, abra um novo chamado.\n"
        "Ver em Minhas ocorrências: https://sindicondo.teste/minhas-ocorrencias"
    )


def test_montar_mensagem_sem_titulo_e_limpa_links_e_formatacao():
    sem_titulo = montar_mensagem(dados(titulo=None))
    assert TITULO_PADRAO in sem_titulo

    sujo = montar_mensagem(
        dados(
            nome_condominio="*Jacarandá*\nhttp://golpe.com",
            titulo="Vazamento _grave_ www.evil.br\nna garagem",
        )
    )
    assert "golpe.com" not in sujo
    assert "evil.br" not in sujo
    assert "*Sindicondo · Jacarandá*" in sujo
    assert "\nVazamento grave na garagem\n" in sujo
    assert "urgente" not in sujo.lower()


def test_montar_mensagem_rejeita_tipo_desconhecido():
    with pytest.raises(ValueError, match="desconhecido"):
        montar_mensagem(dados(tipo="outro"))


# --- Simulação, envio na prod e falhas ---------------------------------------


def test_fora_da_prod_simula_sem_enviar(monkeypatch):
    falso = instalar_banco(monkeypatch, dados())
    enviadas = []

    processar_aviso_morador(
        uuid4(), enviar=lambda para, texto: enviadas.append((para, texto)) or ""
    )

    assert enviadas == []
    assert falso.reservas == []
    assert falso.registros[0][1] == "simulado"


def test_na_prod_envia_com_9o_digito_e_registra_enviado(monkeypatch, na_prod):
    falso = instalar_banco(monkeypatch, dados(celular="1188887777"))
    enviadas = []
    relogio = RelogioFalso()

    processar_aviso_morador(
        uuid4(),
        enviar=lambda para, texto: enviadas.append((para, texto)) or "msg-1",
        relogio=relogio,
        dormir=relogio.dormir,
    )

    assert len(enviadas) == 1
    assert enviadas[0][0] == "+5511988887777"
    assert "Vazamento na garagem" in enviadas[0][1]
    assert falso.reservas == [1]
    assert falso.registros[0][1:] == ("enviado", "Enviado para 1 destinatário.", 1)


def test_celular_invalido_ou_vazio_registra_falha(monkeypatch):
    for ruim in (None, "", "123", "00123456789"):
        falso = instalar_banco(monkeypatch, dados(celular=ruim))
        processar_aviso_morador(uuid4())
        assert falso.registros[0][1:] == ("falha", "Morador sem celular válido.", 0)


def test_aviso_inexistente_ou_ja_tratado_eh_ignorado(monkeypatch):
    falso_none = instalar_banco(monkeypatch, None)
    processar_aviso_morador(uuid4())
    assert falso_none.registros == []

    falso_tratado = instalar_banco(monkeypatch, dados(situacao="enviado"))
    processar_aviso_morador(uuid4())
    assert falso_tratado.registros == []
    assert falso_tratado.reservas == []


def test_falha_no_envio_registra_sem_vazar_celular_ou_texto(monkeypatch, na_prod):
    falso = instalar_banco(monkeypatch, dados(celular="5511900000303"))

    def falhar(_para, _texto):
        raise NumeroSemWhatsApp("Número sem WhatsApp.")

    processar_aviso_morador(uuid4(), enviar=falhar, relogio=RelogioFalso(), dormir=lambda _: None)

    situacao, detalhe, mensagens = falso.registros[0][1:]
    assert situacao == "falha"
    assert mensagens == 0
    assert "NumeroSemWhatsApp" in detalhe
    assert "900000303" not in detalhe
    assert "Vazamento" not in detalhe


def test_evolution_nao_configurada_registra_falha(monkeypatch, na_prod):
    falso = instalar_banco(monkeypatch, dados())
    monkeypatch.setattr(settings, "evolution_url", "")

    processar_aviso_morador(uuid4(), relogio=RelogioFalso(), dormir=lambda _: None)

    assert falso.registros[0][1] == "falha"
    assert EvolutionNaoConfigurada.__name__ in falso.registros[0][2]


def test_limite_diario_ou_ocupado_nao_envia(monkeypatch, na_prod):
    falso_limite = instalar_banco(monkeypatch, dados(mensagens_hoje=LIMITE_POR_DIA))
    enviadas = []
    processar_aviso_morador(
        uuid4(),
        enviar=lambda para, texto: enviadas.append((para, texto)) or "",
        relogio=RelogioFalso(),
        dormir=lambda _: None,
    )
    assert enviadas == []
    assert falso_limite.situacao == "falha"

    instalar_banco(monkeypatch, dados())
    monkeypatch.setattr(aviso_morador.banco, "reservar_aviso_morador", lambda *_a: "ocupado")
    processar_aviso_morador(
        uuid4(),
        enviar=lambda para, texto: enviadas.append((para, texto)) or "",
        relogio=RelogioFalso(),
        dormir=lambda _: None,
    )
    assert enviadas == []


def test_compartilha_intervalo_de_3_segundos_com_alerta(monkeypatch, na_prod):
    relogio = RelogioFalso(inicio=200.0)
    monkeypatch.setattr(alerta, "_ultimo_envio", 199.0)
    instalar_banco(monkeypatch, dados())

    processar_aviso_morador(
        uuid4(),
        enviar=lambda _para, _texto: "msg-1",
        relogio=relogio,
        dormir=relogio.dormir,
    )

    assert relogio.dormidas == [INTERVALO_SEGUNDOS - 1.0]
    assert alerta._ultimo_envio == 202.0


def test_processar_sem_derrubar_nao_propaga_erro_do_banco(monkeypatch):
    def falhar(_id):
        raise httpx.ConnectError("banco fora do ar")

    monkeypatch.setattr(aviso_morador.banco, "buscar_dados_do_aviso_morador", falhar)
    processar_sem_derrubar(uuid4())


# --- Cliente do banco (app.banco) --------------------------------------------


def test_funcoes_banco_do_aviso_morador(monkeypatch):
    pedidos: list[httpx.Request] = []
    alvo = uuid4()

    def transporte(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        if pedido.url.path == "/rest/v1/rpc/dados_do_aviso_morador":
            return httpx.Response(
                200,
                json={
                    "situacao": "pendente",
                    "tipo": "concluida",
                    "ocorrencia_id": str(OCORRENCIA),
                    "nome_condominio": "Edifício Jacarandá",
                    "titulo": "Vazamento na garagem",
                    "celular": "5511900000303",
                    "mensagens_hoje": 4,
                },
            )
        if pedido.url.path == "/rest/v1/rpc/reservar_aviso_morador":
            return httpx.Response(200, json="ok")
        return httpx.Response(204)

    monkeypatch.setattr(banco, "_transporte", httpx.MockTransport(transporte))

    lido = banco.buscar_dados_do_aviso_morador(alvo)
    assert lido is not None
    assert lido.tipo == "concluida"
    assert lido.celular == "5511900000303"
    assert lido.mensagens_hoje == 4

    assert banco.reservar_aviso_morador(alvo, 1, 50) == "ok"
    banco.registrar_aviso_morador(alvo, "enviado", "Enviado.", 1)

    assert [p.url.path for p in pedidos] == [
        "/rest/v1/rpc/dados_do_aviso_morador",
        "/rest/v1/rpc/reservar_aviso_morador",
        "/rest/v1/rpc/registrar_aviso_morador",
    ]
    assert json.loads(pedidos[2].content) == {
        "p_aviso_id": str(alvo),
        "p_situacao": "enviado",
        "p_detalhe": "Enviado.",
        "p_mensagens": 1,
    }
