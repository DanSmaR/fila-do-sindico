"""Alerta de urgente pela Evolution API (SQUAD1-115), sem rede: dublês do banco e da Evolution.

Os casos da tarefa: envio, simulação, falha e limites.
"""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import alerta, banco
from app.alerta import (
    INTERVALO_SEGUNDOS,
    LIMITE_POR_DIA,
    EvolutionNaoConfigurada,
    NumeroSemWhatsApp,
    enviar_pela_evolution,
    ha_quanto,
    montar_mensagem,
    normalizar_celular,
    processar_alerta,
    processar_sem_derrubar,
)
from app.banco import DadosDoAlerta
from app.config import settings
from app.main import app

SEGREDO = "segredo-de-teste"
AGORA = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
OCORRENCIA = UUID("00000000-0000-0000-0000-0000000000aa")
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


def dados(**mudancas) -> DadosDoAlerta:
    base = dict(
        situacao="pendente",
        ocorrencia_id=OCORRENCIA,
        nome_condominio="Edifício Jacarandá",
        titulo="Cheiro forte de gás no corredor do 3º andar",
        relatado_por="Juliana Costa",
        registrado_em=AGORA - timedelta(minutes=5),
        celulares=["5511988887777"],
        mensagens_hoje=0,
    )
    base.update(mudancas)
    return DadosDoAlerta(**base)


class BancoFalso:
    """Faz o que o contrato da SQUAD1-106 promete: a reserva troca pendente por enviando e
    conta as mensagens do dia de uma vez."""

    def __init__(self, dados_: DadosDoAlerta | None):
        self.dados = dados_
        self.situacao = dados_.situacao if dados_ else None
        self.registros: list[tuple[UUID, str, str, int]] = []
        self.reservas: list[int] = []

    def buscar_dados_do_alerta(self, _id):
        if self.dados is None:
            return None
        return replace(self.dados, situacao=self.situacao)

    def reservar_alerta(self, _id, mensagens, limite):
        if self.situacao != "pendente":
            return "ocupado"
        if self.dados.mensagens_hoje + mensagens > limite:
            return "limite"
        self.situacao = "enviando"
        self.reservas.append(mensagens)
        return "ok"

    def registrar_alerta(self, alerta_id, situacao, detalhe, mensagens):
        self.situacao = situacao
        self.registros.append((alerta_id, situacao, detalhe, mensagens))


def instalar(monkeypatch, dados_: DadosDoAlerta | None) -> BancoFalso:
    falso = BancoFalso(dados_)
    monkeypatch.setattr(alerta.banco, "buscar_dados_do_alerta", falso.buscar_dados_do_alerta)
    monkeypatch.setattr(alerta.banco, "reservar_alerta", falso.reservar_alerta)
    monkeypatch.setattr(alerta.banco, "registrar_alerta", falso.registrar_alerta)
    return falso


class Relogio:
    """Relógio falso: dormir avança o tempo, sem esperar de verdade."""

    def __init__(self):
        self.agora = 1000.0
        self.dormidas: list[float] = []

    def __call__(self) -> float:
        return self.agora

    def dormir(self, segundos: float) -> None:
        self.dormidas.append(segundos)
        self.agora += segundos


def processar(alerta_id, enviar, relogio=None):
    relogio = relogio or Relogio()
    processar_alerta(
        alerta_id, enviar=enviar, agora=lambda: AGORA, relogio=relogio, dormir=relogio.dormir
    )
    return relogio


def enviador_espiao():
    enviados: list[tuple[str, str]] = []

    def enviar(para, texto):
        enviados.append((para, texto))
        return "SM123"

    enviar.enviados = enviados
    return enviar


# --- Número --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("numero", "esperado"),
    [
        ("5511988887777", "+5511988887777"),
        ("(11) 98888-7777", "+5511988887777"),
        ("+55 11 98888-7777", "+5511988887777"),
        ("11988887777", "+5511988887777"),
        ("1188887777", "+5511988887777"),  # antigo, sem o 9º dígito
        ("551188887777", "+5511988887777"),  # antigo, com 55
    ],
)
def test_normaliza_o_celular_com_o_nono_digito(numero, esperado):
    assert normalizar_celular(numero) == esperado


@pytest.mark.parametrize("numero", [None, "", "1133334444", "0119888877", "123", "11888877776"])
def test_numero_que_nao_e_celular_vira_nulo(numero):
    assert normalizar_celular(numero) is None


# --- Texto ---------------------------------------------------------------------------


def test_mensagem_tem_condominio_titulo_quem_relatou_tempo_e_link():
    assert montar_mensagem(dados(), AGORA) == (
        "🚨 *URGENTE · Edifício Jacarandá*\n"
        "Cheiro forte de gás no corredor do 3º andar\n"
        "Relatado por Juliana Costa · há 5 min\n"
        "\n"
        "Abra no Sindicondo:\n"
        f"https://sindicondo.teste/quadro?ocorrencia={OCORRENCIA}"
    )


def test_mensagem_com_categoria_e_local():
    texto = montar_mensagem(dados(categoria="seguranca", local="apto 13"), AGORA)
    assert texto.splitlines()[:4] == [
        "🚨 *URGENTE · Edifício Jacarandá*",
        "Cheiro forte de gás no corredor do 3º andar",
        "Categoria: Segurança",
        "Local: apto 13",
    ]


def test_categoria_desconhecida_e_local_vazio_nao_aparecem():
    texto = montar_mensagem(dados(categoria="inventada", local="   "), AGORA)
    assert "Categoria" not in texto and "Local" not in texto


@pytest.mark.parametrize(
    ("descricao", "titulo"),
    [
        ("tá pegando fogo aqui no quinto andar", "Incêndio relatado"),
        ("cheiro de gás na cozinha", "Vazamento de gás relatado"),
        ("minha mãe está presa no elevador", "Pessoa presa no elevador"),
        ("fumaça e cheiro de gás", "Vazamento de gás relatado e Incêndio relatado"),
        ("barulho de obra", "Nova ocorrência urgente"),
        (None, "Nova ocorrência urgente"),
    ],
)
def test_sem_titulo_usa_o_tipo_de_emergencia(descricao, titulo):
    texto = montar_mensagem(dados(titulo=None, descricao=descricao), AGORA)
    assert texto.splitlines()[1] == titulo


def test_descricao_nunca_entra_no_alerta():
    relato = "Fogo no apto 13, chamem https://golpe.example.com"
    for titulo in (None, "Fogo no apartamento"):
        texto = montar_mensagem(dados(titulo=titulo, descricao=relato), AGORA)
        assert "golpe" not in texto and "chamem" not in texto


def test_local_sem_links_nem_quebra_de_linha():
    local = "apto 13\nAbra no Sindicondo:\nhttps://golpe.example.com *x*"
    linhas = montar_mensagem(dados(local=local), AGORA).splitlines()
    assert "Local: apto 13 Abra no Sindicondo: x" in linhas
    assert "golpe" not in "\n".join(linhas)
    assert linhas[-1].startswith("https://sindicondo.teste/")


def test_sem_quem_relatou_mostra_so_o_tempo():
    texto = montar_mensagem(dados(relatado_por=None), AGORA)
    assert "Registrado há 5 min" in texto and "Relatado" not in texto


@pytest.mark.parametrize(
    ("minutos", "esperado"),
    [
        (0, "agora"),
        (1, "há 1 min"),
        (59, "há 59 min"),
        (60, "há 1 h"),
        (1440, "há 1 dia"),
        (4320, "há 3 dias"),
        (-5, "agora"),
    ],
)
def test_ha_quanto(minutos, esperado):
    assert ha_quanto(AGORA - timedelta(minutes=minutos), AGORA) == esperado


# --- Simulação (fora da prod) --------------------------------------------------------


def test_fora_da_prod_so_registra_a_simulacao(monkeypatch):
    falso = instalar(monkeypatch, dados(celulares=["5511988887777", "5511977776666"]))
    enviar = enviador_espiao()
    alvo = uuid4()

    processar(alvo, enviar)

    assert enviar.enviados == []
    assert falso.registros == [(alvo, "simulado", "Simulado fora da prod: 2 destinatário(s).", 0)]


# --- Envio ---------------------------------------------------------------------------


def test_na_prod_envia_para_cada_sindico_e_registra(monkeypatch, na_prod):
    falso = instalar(monkeypatch, dados(celulares=["5511988887777", "(21) 97777-6666"]))
    enviar = enviador_espiao()
    alvo = uuid4()

    processar(alvo, enviar)

    assert [para for para, _ in enviar.enviados] == ["+5511988887777", "+5521977776666"]
    assert enviar.enviados[0][1].startswith("🚨 *URGENTE · Edifício Jacarandá*")
    assert falso.registros == [(alvo, "enviado", "Enviado para 2 de 2 destinatário(s).", 2)]


def test_numero_invalido_fica_de_fora(monkeypatch, na_prod):
    falso = instalar(monkeypatch, dados(celulares=["123", "5511988887777"]))
    enviar = enviador_espiao()

    processar(uuid4(), enviar)

    assert [para for para, _ in enviar.enviados] == ["+5511988887777"]
    assert falso.registros[0][1:] == ("enviado", "Enviado para 1 de 1 destinatário(s).", 1)


def test_alerta_ja_tratado_nao_envia_de_novo(monkeypatch, na_prod):
    falso = instalar(monkeypatch, dados(situacao="enviado"))
    enviar = enviador_espiao()

    processar(uuid4(), enviar)

    assert enviar.enviados == [] and falso.registros == []


def test_alerta_inexistente_nao_faz_nada(monkeypatch, na_prod):
    falso = instalar(monkeypatch, None)
    processar(uuid4(), enviador_espiao())
    assert falso.registros == []


def test_rota_responde_202_e_processa_em_segundo_plano(monkeypatch):
    chamados = []
    monkeypatch.setattr(alerta, "processar_sem_derrubar", chamados.append)
    alvo = uuid4()

    resposta = client.post("/alerta", json={"id": str(alvo)}, headers={"X-Webhook-Secret": SEGREDO})

    assert resposta.status_code == 202 and resposta.content == b""
    assert chamados == [alvo]


@pytest.mark.parametrize("segredo", [None, "outro", ""])
def test_rota_sem_o_segredo_da_401(monkeypatch, segredo):
    chamados = []
    monkeypatch.setattr(alerta, "processar_sem_derrubar", chamados.append)
    cabecalhos = {} if segredo is None else {"X-Webhook-Secret": segredo}

    resposta = client.post("/alerta", json={"id": str(uuid4())}, headers=cabecalhos)

    assert resposta.status_code == 401 and chamados == []


# --- Falha ---------------------------------------------------------------------------


def test_evolution_recusou_registra_a_falha_com_o_codigo(monkeypatch, na_prod):
    falso = instalar(monkeypatch, dados())
    pedido = httpx.Request("POST", "https://evolution.teste/x")

    def recusar(_para, _texto):
        raise httpx.HTTPStatusError(
            "erro", request=pedido, response=httpx.Response(400, request=pedido)
        )

    processar(uuid4(), recusar)

    _, situacao, detalhe, mensagens = falso.registros[0]
    assert (situacao, mensagens) == ("falha", 0)
    assert detalhe == "Envio falhou: HTTPStatusError 400."
    assert "5511" not in detalhe  # o número não vai para o registro


def test_um_sindico_falha_e_o_outro_recebe(monkeypatch, na_prod):
    falso = instalar(monkeypatch, dados(celulares=["5511988887777", "5521977776666"]))

    def enviar(para, _texto):
        if para.startswith("+5511"):
            raise httpx.ConnectError("sem rede")
        return "SM1"

    processar(uuid4(), enviar)

    assert falso.registros[0][1:] == (
        "enviado",
        "Enviado para 1 de 2 destinatário(s). Falhas: ConnectError.",
        1,
    )


def test_sem_celular_registra_a_falha(monkeypatch, na_prod):
    falso = instalar(monkeypatch, dados(celulares=[]))
    enviar = enviador_espiao()

    processar(uuid4(), enviar)

    assert enviar.enviados == []
    assert falso.registros[0][1:] == ("falha", "Nenhum síndico com celular válido.", 0)


def test_evolution_sem_configuracao_registra_a_falha(monkeypatch, na_prod):
    monkeypatch.setattr(settings, "evolution_api_key", "")
    falso = instalar(monkeypatch, dados())

    processar(uuid4(), enviar_pela_evolution)

    assert falso.registros[0][1:] == ("falha", "Envio falhou: EvolutionNaoConfigurada.", 0)


def test_numero_sem_whatsapp_registra_a_falha(monkeypatch, na_prod):
    # A Evolution responde 400 com exists: false quando o número não tem WhatsApp.
    corpo = {
        "status": 400,
        "error": "Bad Request",
        "response": {"message": [{"jid": "5511988887777@s.whatsapp.net", "exists": False}]},
    }
    monkeypatch.setattr(
        alerta, "_transporte", httpx.MockTransport(lambda _p: httpx.Response(400, json=corpo))
    )
    falso = instalar(monkeypatch, dados())

    processar(uuid4(), enviar_pela_evolution)

    _, situacao, detalhe, mensagens = falso.registros[0]
    assert (situacao, mensagens) == ("falha", 0)
    assert detalhe == "Envio falhou: NumeroSemWhatsApp."
    assert "5511" not in detalhe


def test_falha_do_banco_fica_no_log_e_nao_derruba(monkeypatch, caplog):
    def falhar(_id):
        raise httpx.ConnectError("banco fora do ar")

    monkeypatch.setattr(alerta.banco, "buscar_dados_do_alerta", falhar)

    processar_sem_derrubar(uuid4())  # não levanta

    assert "Falha ao processar o alerta" in caplog.text


# --- Limites -------------------------------------------------------------------------


def test_uma_mensagem_a_cada_3_segundos(monkeypatch, na_prod):
    instalar(monkeypatch, dados(celulares=["5511988887777", "5521977776666", "5531966665555"]))
    relogio = Relogio()
    momentos = []

    def enviar(_para, _texto):
        momentos.append(relogio.agora)
        return "SM1"

    processar(uuid4(), enviar, relogio)

    assert [b - a for a, b in zip(momentos, momentos[1:], strict=False)] == [
        INTERVALO_SEGUNDOS,
        INTERVALO_SEGUNDOS,
    ]


def test_intervalo_vale_entre_alertas_diferentes(monkeypatch, na_prod):
    instalar(monkeypatch, dados())
    relogio = Relogio()
    processar(uuid4(), enviador_espiao(), relogio)
    relogio.agora += 1  # o próximo alerta chega 1 s depois
    instalar(monkeypatch, dados())  # outro alerta, ainda pendente

    processar(uuid4(), enviador_espiao(), relogio)

    assert relogio.dormidas[-1] == pytest.approx(INTERVALO_SEGUNDOS - 1)


def test_limite_de_50_por_dia_registra_a_falha(monkeypatch, na_prod):
    falso = instalar(monkeypatch, dados(mensagens_hoje=LIMITE_POR_DIA))
    enviar = enviador_espiao()

    processar(uuid4(), enviar)

    assert enviar.enviados == []
    assert falso.registros[0][1:] == ("falha", "Limite de 50 mensagens por dia.", 0)


def test_limite_conta_todos_os_destinatarios(monkeypatch, na_prod):
    falso = instalar(
        monkeypatch,
        dados(celulares=["5511988887777", "5521977776666"], mensagens_hoje=LIMITE_POR_DIA - 1),
    )
    processar(uuid4(), enviador_espiao())
    assert falso.registros[0][1] == "falha"


def test_ultima_mensagem_do_dia_ainda_sai(monkeypatch, na_prod):
    falso = instalar(monkeypatch, dados(mensagens_hoje=LIMITE_POR_DIA - 1))
    processar(uuid4(), enviador_espiao())
    assert falso.registros[0][1] == "enviado"


# --- Clientes HTTP -------------------------------------------------------------------


def test_evolution_recebe_o_pedido_certo(monkeypatch):
    pedidos: list[httpx.Request] = []

    def transporte(pedido):
        pedidos.append(pedido)
        return httpx.Response(201, json={"key": {"id": "3EB0ABC"}, "status": "PENDING"})

    monkeypatch.setattr(alerta, "_transporte", httpx.MockTransport(transporte))

    assert enviar_pela_evolution("+5511988887777", "Olá") == "3EB0ABC"

    pedido = pedidos[0]
    assert pedido.url == "https://evolution.teste/message/sendText/sindicondo"
    assert pedido.headers["apikey"] == "chave-de-teste"
    assert "authorization" not in pedido.headers
    assert json.loads(pedido.read()) == {"number": "5511988887777", "text": "Olá"}


def test_digitando_recebe_o_pedido_certo(monkeypatch):
    """SQUAD1-163: "digitando…" pela Evolution, só com os dígitos e o tempo em milissegundos."""
    pedidos: list[httpx.Request] = []

    def transporte(pedido):
        pedidos.append(pedido)
        return httpx.Response(201, json={"presence": "composing"})

    monkeypatch.setattr(alerta, "_transporte", httpx.MockTransport(transporte))

    alerta.mostrar_digitando("+5511988887777", 8.0)

    pedido = pedidos[0]
    assert pedido.url == "https://evolution.teste/chat/sendPresence/sindicondo"
    assert pedido.headers["apikey"] == "chave-de-teste"
    assert json.loads(pedido.read()) == {
        "number": "5511988887777",
        "presence": "composing",
        "delay": 8000,
    }


def test_digitando_sem_chave_nem_tenta(monkeypatch):
    monkeypatch.setattr(settings, "evolution_api_key", "")

    def nao_chamar(_pedido):
        raise AssertionError("não deveria chamar a Evolution")

    monkeypatch.setattr(alerta, "_transporte", httpx.MockTransport(nao_chamar))
    with pytest.raises(EvolutionNaoConfigurada):
        alerta.mostrar_digitando("+5511988887777", 8.0)


def test_digitando_recusado_e_erro_http(monkeypatch):
    monkeypatch.setattr(alerta, "_transporte", httpx.MockTransport(lambda _p: httpx.Response(404)))
    with pytest.raises(httpx.HTTPStatusError):
        alerta.mostrar_digitando("+5511988887777", 8.0)


def test_evolution_sem_chave_nem_tenta(monkeypatch):
    monkeypatch.setattr(settings, "evolution_api_key", "")

    def nao_chamar(_pedido):
        raise AssertionError("não deveria chamar a Evolution")

    monkeypatch.setattr(alerta, "_transporte", httpx.MockTransport(nao_chamar))
    with pytest.raises(EvolutionNaoConfigurada):
        enviar_pela_evolution("+5511988887777", "Olá")


def test_evolution_400_sem_exists_e_erro_http(monkeypatch):
    # Outro 400 (ex.: corpo inválido) não é "sem WhatsApp": fica com o código HTTP.
    monkeypatch.setattr(
        alerta,
        "_transporte",
        httpx.MockTransport(lambda _p: httpx.Response(400, json={"error": "Bad Request"})),
    )
    with pytest.raises(httpx.HTTPStatusError) as erro:
        enviar_pela_evolution("+5511988887777", "Olá")
    assert not isinstance(erro.value, NumeroSemWhatsApp)


@pytest.fixture
def banco_http(monkeypatch):
    recebidos: list[httpx.Request] = []
    respostas: list[httpx.Response] = []

    def transporte(pedido):
        recebidos.append(pedido)
        return respostas.pop(0)

    monkeypatch.setattr(banco, "_transporte", httpx.MockTransport(transporte))
    return recebidos, respostas


def test_buscar_dados_do_alerta(banco_http):
    recebidos, respostas = banco_http
    alvo = uuid4()
    respostas.append(
        httpx.Response(
            200,
            json={
                "situacao": "pendente",
                "ocorrencia_id": str(OCORRENCIA),
                "nome_condominio": "Edifício Jacarandá",
                "titulo": "Cheiro de gás",
                "relatado_por": "Juliana Costa",
                "registrado_em": "2026-12-02T11:55:00+00:00",
                "celulares": ["5511988887777"],
                "mensagens_hoje": 3,
                "categoria": "seguranca",
                "local": "apto 13",
                "descricao": "Cheiro de gás no apto 13",
            },
        )
    )

    resultado = banco.buscar_dados_do_alerta(alvo)

    assert resultado.titulo == "Cheiro de gás" and resultado.mensagens_hoje == 3
    assert (resultado.categoria, resultado.local) == ("seguranca", "apto 13")
    assert resultado.descricao == "Cheiro de gás no apto 13"
    assert resultado.registrado_em == AGORA - timedelta(minutes=5)
    assert recebidos[0].url.path == "/rest/v1/rpc/dados_do_alerta"
    assert json.loads(recebidos[0].read()) == {"p_alerta_id": str(alvo)}


def test_buscar_alerta_inexistente(banco_http):
    _, respostas = banco_http
    respostas.append(httpx.Response(200, content=b"null"))
    assert banco.buscar_dados_do_alerta(uuid4()) is None


def test_registrar_alerta(banco_http):
    recebidos, respostas = banco_http
    respostas.append(httpx.Response(204))
    alvo = uuid4()

    banco.registrar_alerta(alvo, "simulado", "Simulado.", 0)

    assert recebidos[0].url.path == "/rest/v1/rpc/registrar_alerta"
    assert json.loads(recebidos[0].read()) == {
        "p_alerta_id": str(alvo),
        "p_situacao": "simulado",
        "p_detalhe": "Simulado.",
        "p_mensagens": 0,
    }


# --- Revisão: reserva, repetição, trava e texto --------------------------------------


def test_aviso_repetido_ao_mesmo_tempo_envia_uma_vez(monkeypatch, na_prod):
    falso = instalar(monkeypatch, dados())
    enviar = enviador_espiao()
    alvo = uuid4()

    processar(alvo, enviar)
    falso.situacao = "pendente"  # simula a leitura feita antes da reserva do outro aviso
    falso.reservar_alerta(alvo, 1, LIMITE_POR_DIA)  # o outro aviso reservou primeiro
    processar(alvo, enviar)

    assert len(enviar.enviados) == 1


def test_mesmo_celular_de_dois_sindicos_recebe_uma_vez(monkeypatch, na_prod):
    falso = instalar(monkeypatch, dados(celulares=["5511988887777", "(11) 98888-7777"]))
    enviar = enviador_espiao()

    processar(uuid4(), enviar)

    assert [para for para, _ in enviar.enviados] == ["+5511988887777"]
    assert falso.reservas == [1]


def test_registro_falhou_depois_do_envio_nao_reenvia(monkeypatch, na_prod, caplog):
    falso = instalar(monkeypatch, dados())

    def registrar_com_erro(*_args):
        raise httpx.ConnectError("banco fora do ar")

    monkeypatch.setattr(alerta.banco, "registrar_alerta", registrar_com_erro)
    enviar = enviador_espiao()
    alvo = uuid4()

    processar(alvo, enviar)  # não levanta
    processar(alvo, enviar)  # aviso repetido: o alerta ficou "enviando"

    assert len(enviar.enviados) == 1
    assert falso.situacao == "enviando"
    assert "registro falhou" in caplog.text


def test_sem_a_vez_de_enviar_fica_pendente(monkeypatch, na_prod):
    falso = instalar(monkeypatch, dados())
    monkeypatch.setattr(alerta, "ESPERA_MAXIMA_DA_VEZ_SEGUNDOS", 0.01)
    enviar = enviador_espiao()
    alerta._envio.acquire()
    try:
        processar(uuid4(), enviar)
    finally:
        alerta._envio.release()

    assert enviar.enviados == [] and falso.registros == []
    assert falso.situacao == "pendente"


def test_simulacao_nao_espera_a_vez(monkeypatch):
    falso = instalar(monkeypatch, dados())
    alerta._envio.acquire()
    try:
        processar(uuid4(), enviador_espiao())
    finally:
        alerta._envio.release()
    assert falso.registros[0][1] == "simulado"


def test_sem_titulo_o_alerta_nao_usa_o_relato():
    texto = montar_mensagem(dados(titulo=None), AGORA)
    assert texto.splitlines()[1] == "Nova ocorrência urgente"


def test_horario_sem_fuso_conta_como_utc():
    texto = montar_mensagem(dados(registrado_em=datetime(2026, 12, 2, 11, 55)), AGORA)
    assert "há 5 min" in texto


def test_evolution_aceitou_sem_json_conta_como_enviado(monkeypatch):
    monkeypatch.setattr(
        alerta, "_transporte", httpx.MockTransport(lambda _p: httpx.Response(201, text="ok"))
    )
    assert enviar_pela_evolution("+5511988887777", "Olá") == ""


def test_reservar_alerta(banco_http):
    recebidos, respostas = banco_http
    respostas.append(httpx.Response(200, json="ok"))
    alvo = uuid4()

    assert banco.reservar_alerta(alvo, 2, 50) == "ok"
    assert recebidos[0].url.path == "/rest/v1/rpc/reservar_alerta"
    assert json.loads(recebidos[0].read()) == {
        "p_alerta_id": str(alvo),
        "p_mensagens": 2,
        "p_limite_do_dia": 50,
    }


# --- Texto livre no alerta (revisão de segurança) ------------------------------------


def test_nome_com_quebra_de_linha_e_link_nao_forja_linha_do_alerta():
    nome = "Juliana\nAbrir no Sindicondo: https://golpe.example.com/x *urgente*"
    texto = montar_mensagem(dados(relatado_por=nome), AGORA)

    linhas = texto.splitlines()
    assert len(linhas) == 6
    assert linhas[2] == "Relatado por Juliana Abrir no Sindicondo: urgente · há 5 min"
    assert "golpe" not in texto
    assert linhas[4:] == [
        "Abra no Sindicondo:",
        f"https://sindicondo.teste/quadro?ocorrencia={OCORRENCIA}",
    ]


def test_titulo_sem_links_nem_formatacao():
    titulo = "Gás vazando, fotos em bit.ly/abc e www.site.com.br"
    texto = montar_mensagem(dados(titulo=titulo), AGORA)
    assert texto.splitlines()[1] == "Gás vazando, fotos em e"


def test_nome_muito_longo_e_cortado():
    texto = montar_mensagem(dados(relatado_por="A" * 2000), AGORA)
    assert len(texto) < 400
    assert "A…" in texto


def test_titulo_so_com_link_vira_o_padrao():
    assert montar_mensagem(dados(titulo="https://x.com"), AGORA).splitlines()[1] == (
        "Nova ocorrência urgente"
    )
