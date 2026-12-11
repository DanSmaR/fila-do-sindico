"""Agente do bot do WhatsApp (SQUAD1-141): o que o código garante, com um modelo de roteiro.

O texto da IA não é testado aqui (ele muda a cada conversa). O que vale é o que o código impede
ou faz: confirmação em dois passos, emergência só depois da orientação, nada gravado de quem não
tem cadastro e o aviso quando a IA falha.
"""

import asyncio
from uuid import UUID, uuid4

import pytest
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app import bot_agente
from app import bot_ferramentas as ferramentas
from app import bot_travas as travas
from app.config import settings

CELULAR = "+5511999998888"
CONDOMINIO = UUID("00000000-0000-0000-0000-00000000c101")
IMOVEL = UUID("00000000-0000-0000-0000-0000000000e1")
OCORRENCIA = UUID("00000000-0000-0000-0000-000000000901")


def identificacao(situacao: str = "aprovado") -> ferramentas.IdentificacaoMorador:
    cadastrado = situacao != "nao_cadastrado"
    return ferramentas.IdentificacaoMorador(
        situacao=situacao,
        celular="5511999998888" if cadastrado else None,
        morador_id=uuid4() if cadastrado else None,
        nome="Juliana Costa" if cadastrado else None,
        condominios=(
            ferramentas.CondominioMorador(
                condominio_id=CONDOMINIO,
                condominio_nome="Edifício Jacarandá",
                unidades=(ferramentas.UnidadeMorador(IMOVEL, "A", "301"),),
            ),
        )
        if situacao == "aprovado"
        else (),
        chamados_abertos=(),
    )


class Banco:
    """Faz o papel das funções bot_* do Supabase e guarda cada chamada."""

    def __init__(self, situacao: str = "aprovado") -> None:
        self.situacao = situacao
        self.mensagens: list[tuple[str, str, UUID | None]] = []
        self.chamados: list[dict] = []
        self.emergencias: list[dict] = []
        self.atualizacoes: list[dict] = []
        self.conversa_id = uuid4()
        self.falha_ao_identificar = False
        self.consultas = 0
        # SQUAD1-164: a conversa gravada que o bot relê depois de um reinício.
        self.recente = ferramentas.ConversaRecente(None, ())
        self.leituras = 0
        self.falha_ao_ler = False

    def identificar_morador(self, celular: str, **_) -> ferramentas.IdentificacaoMorador:
        self.consultas += 1
        if self.falha_ao_identificar:
            raise RuntimeError("banco fora do ar")
        return identificacao(self.situacao)

    def ler_conversa_recente(self, celular, **_) -> ferramentas.ConversaRecente:
        self.leituras += 1
        if self.falha_ao_ler:
            raise RuntimeError("banco fora do ar")
        return self.recente

    def registrar_mensagem_conversa(self, celular, direcao, conteudo, *, conversa_id=None, **_):
        self.mensagens.append((direcao, conteudo, conversa_id))
        return ferramentas.MensagemRegistrada(conversa_id or self.conversa_id, uuid4())

    def _chamado(self, numero: int) -> ferramentas.ChamadoRegistrado:
        return ferramentas.ChamadoRegistrado(
            ocorrencia_id=OCORRENCIA,
            numero=numero,
            condominio_id=CONDOMINIO,
            imovel_id=IMOVEL,
            status="Pendente",
            link="http://app.teste/minhas-ocorrencias",
        )

    def abrir_chamado(self, celular, descricao, **dados):
        self.chamados.append({"descricao": descricao, **dados})
        return self._chamado(128)

    def registrar_emergencia(self, celular, descricao, **dados):
        self.emergencias.append({"descricao": descricao, **dados})
        return self._chamado(129)

    def atualizar_chamado(self, celular, ocorrencia_id, **dados):
        self.atualizacoes.append({"ocorrencia_id": ocorrencia_id, **dados})
        return ferramentas.ChamadoAtualizado(ocorrencia_id, 129, "corredor", "gás", "Pendente")

    def consultar_chamados(self, celular, **_):
        return [
            ferramentas.ChamadoMorador(
                OCORRENCIA,
                128,
                "Edifício Jacarandá",
                "garagem",
                "vazamento",
                "Em análise",
                "http://app.teste/minhas-ocorrencias",
            )
        ]


@pytest.fixture
def banco(monkeypatch) -> Banco:
    falso = Banco()
    for nome in (
        "identificar_morador",
        "ler_conversa_recente",
        "registrar_mensagem_conversa",
        "abrir_chamado",
        "registrar_emergencia",
        "atualizar_chamado",
        "consultar_chamados",
    ):
        monkeypatch.setattr(ferramentas, nome, getattr(falso, nome))
    return falso


@pytest.fixture(autouse=True)
def sem_conversas(monkeypatch):
    monkeypatch.setattr(settings, "app_url", "http://app.teste")
    bot_agente.esquecer_conversas()
    travas.limites.esquecer()
    yield
    bot_agente.esquecer_conversas()
    travas.limites.esquecer()


class Roteiro:
    """Modelo de teste: em cada resposta, chama as ferramentas do roteiro e depois escreve."""

    def __init__(self, *turnos: tuple[list[tuple[str, dict]], str]) -> None:
        self.turnos = list(turnos)
        self.vistos: list[list[ModelMessage]] = []
        self.retornos: list[str] = []
        self.instrucoes: list[str | None] = []
        # Ferramentas que a IA tinha à mão no começo de cada resposta.
        self.ferramentas: list[list[str]] = []

    def modelo(self) -> FunctionModel:
        return FunctionModel(self._responder)

    def _responder(self, mensagens: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        ultima = mensagens[-1]
        assert isinstance(ultima, ModelRequest)
        retornos = [p for p in ultima.parts if isinstance(p, ToolReturnPart)]
        if retornos:
            self.retornos.extend(str(p.content) for p in retornos)
            return ModelResponse(parts=[TextPart(self.turnos.pop(0)[1])])
        self.vistos.append(list(mensagens))
        self.instrucoes.append(ultima.instructions)
        self.ferramentas.append([f.name for f in info.function_tools])
        chamadas, texto = self.turnos[0]
        if not chamadas:
            self.turnos.pop(0)
            return ModelResponse(parts=[TextPart(texto)])
        return ModelResponse(parts=[ToolCallPart(nome, args) for nome, args in chamadas])


def responder(roteiro: Roteiro, *mensagens: str, agora: float = 1000.0):
    return asyncio.run(
        bot_agente.responder(CELULAR, list(mensagens), modelo=roteiro.modelo(), agora=agora)
    )


def enviar(resposta) -> None:
    """O que o ritmo faz depois de mandar a resposta."""
    if resposta.depois_de_enviar is not None:
        asyncio.run(resposta.depois_de_enviar())


PROPOR = (
    "propor_chamado",
    {
        "descricao": "Água caindo do teto da garagem",
        "local": "garagem, perto da vaga 12",
        "local_amplo": False,
        "condominio_id": str(CONDOMINIO),
        "imovel_id": str(IMOVEL),
    },
)
CONFIRMAR = ("confirmar_chamado", {})
EMERGENCIA = (
    "registrar_emergencia",
    {"descricao": "Cheiro forte de gás", "local": "corredor", "condominio_id": str(CONDOMINIO)},
)


# --- Confirmação em dois passos (regra 9) -------------------------------------


def test_chamado_so_abre_na_resposta_seguinte_a_do_resumo(banco):
    roteiro = Roteiro(
        ([PROPOR], "Quer que eu avise o síndico do vazamento na garagem?"),
        ([CONFIRMAR], "Pronto, chamado 128 aberto: http://app.teste/minhas-ocorrencias"),
    )

    primeira = responder(roteiro, "tá caindo água do teto da garagem", "perto da vaga 12")
    enviar(primeira)
    assert banco.chamados == []
    # SQUAD1-164: sem um rascunho que a pessoa já viu, a IA nem vê confirmar_chamado.
    assert "confirmar_chamado" not in roteiro.ferramentas[0]

    segunda = responder(roteiro, "pode sim, obrigada")
    enviar(segunda)
    assert "confirmar_chamado" in roteiro.ferramentas[1]
    assert len(banco.chamados) == 1
    chamado = banco.chamados[0]
    assert chamado["local"] == "garagem, perto da vaga 12"
    assert chamado["condominio_id"] == CONDOMINIO
    assert chamado["imovel_id"] == IMOVEL
    assert chamado["conversa_id"] == banco.conversa_id
    assert any("Número 128" in r and "minhas-ocorrencias" in r for r in roteiro.retornos)


def test_confirmar_sem_rascunho_nao_abre(banco):
    roteiro = Roteiro(([], "Me conta o que aconteceu?"))
    enviar(responder(roteiro, "pode abrir"))
    assert banco.chamados == []
    assert "confirmar_chamado" not in roteiro.ferramentas[0]


def test_desistir_descarta_o_rascunho(banco):
    roteiro = Roteiro(
        ([PROPOR], "Quer que eu avise o síndico?"),
        ([("descartar_proposta", {})], "Tudo bem, não abri nada."),
        ([CONFIRMAR], "..."),
    )
    enviar(responder(roteiro, "vazamento na garagem, vaga 12"))
    enviar(responder(roteiro, "deixa pra lá"))
    enviar(responder(roteiro, "sim"))
    assert banco.chamados == []


def test_rascunho_some_quando_a_conversa_expira(banco):
    roteiro = Roteiro(([PROPOR], "Quer que eu avise o síndico?"), ([CONFIRMAR], "..."))
    enviar(responder(roteiro, "vazamento na garagem", agora=1000.0))
    depois = 1000.0 + bot_agente.CONVERSA_EXPIRA_SEGUNDOS + 1
    enviar(responder(roteiro, "sim", agora=depois))
    assert banco.chamados == []


def _sem_ia(mensagens, info):
    raise AssertionError("pendente e número sem cadastro não chamam a IA")


def responder_sem_ia(*mensagens: str, agora: float = 1000.0):
    return asyncio.run(
        bot_agente.responder(CELULAR, list(mensagens), modelo=FunctionModel(_sem_ia), agora=agora)
    )


def test_cadastro_pendente_recebe_texto_fixo_sem_a_ia_e_a_conversa_e_gravada(banco):
    banco.situacao = "pendente"
    resposta = responder_sem_ia("vazamento na garagem")
    enviar(resposta)
    assert "espera a aprovação do síndico" in resposta.texto
    assert banco.chamados == []
    assert [m[0] for m in banco.mensagens] == ["entrada", "saida"]


def test_numero_sem_cadastro_recebe_texto_fixo_sem_a_ia(banco):
    banco.situacao = "nao_cadastrado"
    resposta = responder_sem_ia("oi")
    enviar(resposta)
    assert "http://app.teste/cadastro" in resposta.texto
    assert banco.mensagens == []
    assert bot_agente._conversas == {}


def test_emergencia_de_pendente_recebe_a_orientacao_fixa_sem_registrar(banco):
    banco.situacao = "pendente"
    resposta = responder_sem_ia("cheiro de gás na cozinha")
    enviar(resposta)
    assert "isqueiro" in resposta.texto
    assert "espera a aprovação do síndico" in resposta.texto
    assert banco.emergencias == []


# --- Emergência (regras 15, 16 e 19) ------------------------------------------


def test_emergencia_so_e_gravada_depois_de_a_orientacao_sair(banco):
    roteiro = Roteiro(([EMERGENCIA], "Não acenda luz... Bombeiros 193. O síndico foi avisado."))
    resposta = responder(roteiro, "cheiro forte de gás no corredor")

    assert banco.emergencias == []
    enviar(resposta)
    assert len(banco.emergencias) == 1
    assert banco.emergencias[0]["descricao"] == "Cheiro forte de gás"
    assert banco.emergencias[0]["condominio_id"] == CONDOMINIO
    # A orientação foi gravada antes do registro da emergência.
    assert banco.mensagens[-1][0] == "saida"


def test_emergencia_sem_cadastro_recebe_a_orientacao_fixa_e_nao_grava_nada(banco):
    banco.situacao = "nao_cadastrado"
    resposta = responder_sem_ia("cheiro forte de gás no corredor")
    enviar(resposta)
    for ponto in ("luz", "fósforo", "isqueiro", "elevador", "janelas", "193"):
        assert ponto in resposta.texto
    assert "http://app.teste/cadastro" in resposta.texto
    assert banco.emergencias == []
    assert banco.mensagens == []


def test_so_uma_emergencia_por_resposta(banco):
    roteiro = Roteiro(([EMERGENCIA, EMERGENCIA], "Saia do prédio. Bombeiros 193."))
    enviar(responder(roteiro, "gás e fumaça"))
    assert len(banco.emergencias) == 1


def test_atualizar_chamado_passa_o_complemento(banco):
    atualizar = (
        "atualizar_chamado",
        {"ocorrencia_id": str(OCORRENCIA), "local": "corredor do 3º andar"},
    )
    roteiro = Roteiro(([atualizar], "Anotei o local."))
    enviar(responder(roteiro, "é no corredor do 3º andar"))
    assert banco.atualizacoes == [
        {
            "ocorrencia_id": OCORRENCIA,
            "descricao_complemento": None,
            "local": "corredor do 3º andar",
        }
    ]


def test_atualizar_com_id_invalido_nao_chama_o_banco(banco):
    roteiro = Roteiro(([("atualizar_chamado", {"ocorrencia_id": "129"})], "Qual chamado?"))
    enviar(responder(roteiro, "é no corredor"))
    assert banco.atualizacoes == []


# --- Gravação da conversa (regra 22 e decisão da Riane) -----------------------


def test_morador_tem_entrada_e_saida_gravadas_na_mesma_conversa(banco):
    roteiro = Roteiro(([], "Oi, Juliana! O que houve?"))
    enviar(responder(roteiro, "oi", "tudo bem?"))
    assert [(d, c) for d, c, _ in banco.mensagens] == [
        ("entrada", "oi"),
        ("entrada", "tudo bem?"),
        ("saida", "Oi, Juliana! O que houve?"),
    ]
    assert banco.mensagens[-1][2] == banco.conversa_id


def test_depois_de_abrir_a_proxima_mensagem_comeca_outra_conversa(banco):
    roteiro = Roteiro(
        ([PROPOR], "Posso abrir?"),
        ([CONFIRMAR], "Chamado 128 aberto."),
        ([], "De nada!"),
    )
    enviar(responder(roteiro, "vazamento na garagem, vaga 12"))
    enviar(responder(roteiro, "pode"))
    enviar(responder(roteiro, "obrigada"))
    entrada_depois = [m for m in banco.mensagens if m[1] == "obrigada"][0]
    assert entrada_depois[2] is None


# --- Contexto e histórico (regra 4) -------------------------------------------


def test_contexto_do_cadastro_vai_para_o_agente(banco):
    roteiro = Roteiro(([], "Oi, Juliana!"))
    responder(roteiro, "oi")
    instrucoes = roteiro.instrucoes[0] or ""
    assert "Juliana Costa" in instrucoes
    assert '"situacao": "aprovado"' in instrucoes
    assert str(IMOVEL) in instrucoes
    assert "Bombeiros 193" in instrucoes


def test_instrucoes_pedem_ponto_de_referencia_em_area_grande(banco):
    """SQUAD1-161: "vazamento na garagem" pede uma referência (uma vez só) antes de propor."""
    roteiro = Roteiro(([], "Perto de qual vaga, mais ou menos?"))
    responder(roteiro, "vazamento na garagem")
    instrucoes = roteiro.instrucoes[0] or ""
    assert "O ONDE TEM QUE LEVAR AO PONTO" in instrucoes
    assert "Não sugira nem chute o lugar" in instrucoes
    assert "parede externa" in instrucoes
    assert "São no máximo 2 perguntas sobre o local" in instrucoes
    assert "sem perguntar de novo" in instrucoes
    assert "Não suponha como é o lugar" in instrucoes
    assert "Em qual subsolo" not in instrucoes
    assert "local_amplo" in instrucoes
    assert "nunca vem antes da orientação" in instrucoes


PROPOR_AMPLO = (
    "propor_chamado",
    {
        "descricao": "Parede descascando",
        "local": "parede externa",
        "local_amplo": True,
        "condominio_id": str(CONDOMINIO),
        "imovel_id": str(IMOVEL),
    },
)


def test_local_amplo_repetido_passa_na_resposta_seguinte(banco):
    """SQUAD1-161: o 1º rascunho amplo é recusado; se a pessoa não souber, o mesmo local vale."""
    roteiro = Roteiro(
        ([PROPOR_AMPLO], "Em qual bloco, perto de onde?"),
        ([PROPOR_AMPLO], "Posso abrir o chamado da parede externa?"),
        ([CONFIRMAR], "Pronto, chamado 128 aberto: http://app.teste/minhas-ocorrencias"),
    )
    enviar(responder(roteiro, "a parede tá descascando, parede externa"))
    conversa = bot_agente._conversas[CELULAR]
    assert conversa.proposta is None
    assert "local ainda é amplo" in roteiro.retornos[0]

    enviar(responder(roteiro, "não sei dizer", agora=1100.0))
    assert conversa.proposta is not None
    assert conversa.proposta.local == "parede externa"

    enviar(responder(roteiro, "pode", agora=1200.0))
    assert len(banco.chamados) == 1
    assert conversa.pediu_referencia_no_turno is None
    assert conversa.perguntas_de_local == 0


def _propor_em(local: str) -> tuple[str, dict]:
    return ("propor_chamado", {**PROPOR_AMPLO[1], "local": local})


def test_local_amplo_novo_pede_mais_uma_referencia(banco):
    """Teste da Riane (09/12): "parede" e depois "parede externa", ainda amplo, pergunta de novo."""
    roteiro = Roteiro(
        ([_propor_em("parede")], "Onde fica essa parede?"),
        ([_propor_em("Parede externa")], "Em qual bloco, perto de onde?"),
        ([_propor_em("parede externa, lado da piscina")], "Posso abrir o chamado?"),
    )
    enviar(responder(roteiro, "a parede está descascando"))
    conversa = bot_agente._conversas[CELULAR]
    assert conversa.proposta is None

    enviar(responder(roteiro, "parede externa", agora=1100.0))
    assert conversa.proposta is None
    assert conversa.perguntas_de_local == 2

    enviar(responder(roteiro, "do lado da piscina", agora=1200.0))
    assert conversa.proposta is not None
    assert conversa.proposta.local == "parede externa, lado da piscina"


def test_local_amplo_pergunta_no_maximo_duas_vezes(banco):
    """Depois de 2 perguntas sobre o local, aceita o que a pessoa disser, mesmo amplo."""
    roteiro = Roteiro(
        ([_propor_em("parede")], "Onde fica essa parede?"),
        ([_propor_em("parede externa")], "Em qual bloco, perto de onde?"),
        ([_propor_em("fachada")], "Posso abrir o chamado da fachada?"),
    )
    enviar(responder(roteiro, "a parede está descascando"))
    enviar(responder(roteiro, "parede externa", agora=1100.0))
    enviar(responder(roteiro, "na fachada", agora=1200.0))
    conversa = bot_agente._conversas[CELULAR]
    assert conversa.proposta is not None
    assert conversa.proposta.local == "fachada"


def test_local_amplo_nao_passa_na_mesma_resposta_da_recusa(banco):
    """Chamar de novo na mesma resposta não fura a pergunta de referência."""
    roteiro = Roteiro(([PROPOR_AMPLO, PROPOR_AMPLO], "Em qual bloco, perto de onde?"))
    enviar(responder(roteiro, "parede externa descascando"))
    assert bot_agente._conversas[CELULAR].proposta is None


def test_historico_da_conversa_vai_na_resposta_seguinte(banco):
    roteiro = Roteiro(([], "Oi! O que houve?"), ([], "Onde?"))
    responder(roteiro, "oi")
    responder(roteiro, "tá vazando aqui")
    textos = [
        parte.content
        for mensagem in roteiro.vistos[1]
        if isinstance(mensagem, ModelRequest)
        for parte in mensagem.parts
        if isinstance(parte, UserPromptPart)
    ]
    assert textos == ["oi", "tá vazando aqui"]


def test_consultar_chamados_devolve_status_e_link(banco):
    roteiro = Roteiro(([("consultar_chamados", {})], "O 128 está em análise."))
    responder(roteiro, "já resolveram?")
    assert '"numero": 128' in roteiro.retornos[0]
    assert "Em análise" in roteiro.retornos[0]
    assert "minhas-ocorrencias" in roteiro.retornos[0]


def test_cortar_historico_comeca_numa_mensagem_da_pessoa():
    mensagens: list[ModelMessage] = []
    for i in range(30):
        mensagens.append(ModelRequest(parts=[UserPromptPart(f"pergunta {i}")]))
        mensagens.append(ModelResponse(parts=[ToolCallPart("consultar_chamados", {})]))
        mensagens.append(ModelRequest(parts=[ToolReturnPart("consultar_chamados", "[]")]))
    cortado = bot_agente.cortar_historico(mensagens)
    assert len(cortado) <= bot_agente.HISTORICO_MAXIMO
    primeira = cortado[0]
    assert isinstance(primeira, ModelRequest)
    assert isinstance(primeira.parts[0], UserPromptPart)


# --- Falha da IA (requisito não funcional) ------------------------------------


def test_falha_da_ia_manda_o_aviso_com_o_link_e_nao_grava_emergencia(banco):
    chamadas = 0

    def quebra(mensagens, info):
        nonlocal chamadas
        chamadas += 1
        if chamadas == 1:
            return ModelResponse(parts=[ToolCallPart(*EMERGENCIA)])
        raise RuntimeError("503 UNAVAILABLE")

    resposta = asyncio.run(
        bot_agente.responder(CELULAR, ["a pia tá entupida"], modelo=FunctionModel(quebra))
    )
    enviar(resposta)
    assert resposta.texto.startswith("Desculpe, não consegui responder agora.")
    assert "http://app.teste/minhas-ocorrencias" in resposta.texto
    assert banco.emergencias == []


def _falha(mensagens, info):
    raise RuntimeError("503 UNAVAILABLE")


def responder_com_falha(*mensagens: str):
    return asyncio.run(bot_agente.responder(CELULAR, list(mensagens), modelo=FunctionModel(_falha)))


def test_emergencia_com_a_ia_fora_recebe_a_orientacao_fixa_e_e_registrada(banco):
    resposta = responder_com_falha("cheiro forte de gás no corredor")
    texto = resposta.texto
    for ponto in ("luz", "fósforo", "isqueiro", "elevador", "janelas", "193"):
        assert ponto in texto
    assert "síndico foi avisado" in texto
    assert banco.emergencias == []  # só depois de a orientação sair
    enviar(resposta)
    assert len(banco.emergencias) == 1
    emergencia = banco.emergencias[0]
    assert emergencia["descricao"] == "cheiro forte de gás no corredor"
    assert emergencia["condominio_id"] == CONDOMINIO
    assert emergencia["imovel_id"] == IMOVEL


def test_emergencia_sem_cadastro_com_a_ia_fora_so_recebe_a_orientacao(banco):
    banco.situacao = "nao_cadastrado"
    resposta = responder_com_falha("meu filho tá preso no elevador")
    enviar(resposta)
    assert "não force a porta" in resposta.texto
    assert "alarme" in resposta.texto
    assert "193" in resposta.texto
    assert "http://app.teste/cadastro" in resposta.texto
    assert banco.emergencias == []
    assert banco.mensagens == []


def test_orientacao_fixa_junta_as_emergencias_citadas(banco):
    resposta = responder_com_falha("tem fumaça e cheiro de gás na garagem")
    assert "Gás:" in resposta.texto
    assert "Fogo ou fumaça:" in resposta.texto


@pytest.mark.parametrize(
    ("texto", "tipos"),
    [
        ("cheiro de gas no 302", ["gas"]),
        ("INCÊNDIO no lixo", ["fogo"]),
        ("tem uma senhora presa no elevador", ["elevador"]),
        ("fumaça de churrasco no salão", []),
        ("o portão tá preso", []),
        ("as vagas da garagem", []),
    ],
)
def test_tipos_de_emergencia(texto: str, tipos: list[str]):
    assert bot_agente.tipos_de_emergencia(texto) == tipos


def test_falha_ao_identificar_com_emergencia_manda_a_orientacao_sem_gravar(banco):
    banco.falha_ao_identificar = True
    resposta = asyncio.run(bot_agente.responder(CELULAR, ["fogo na cozinha do 12"]))
    enviar(resposta)
    assert "saia pela escada" in resposta.texto
    assert banco.emergencias == []
    assert banco.mensagens == []


def test_modelo_tenta_de_novo_so_quando_o_google_falha(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "chave-falsa")
    modelo = bot_agente.criar_modelo()
    opcoes = modelo.client._api_client._http_options.retry_options
    assert opcoes.attempts == 2
    assert 503 in opcoes.http_status_codes
    assert 429 not in opcoes.http_status_codes


def test_sem_chave_da_gemini_manda_o_aviso(banco):
    resposta = asyncio.run(bot_agente.responder(CELULAR, ["oi"]))
    assert resposta.texto.startswith("Desculpe, não consegui responder agora.")


def test_sem_cadastro_o_aviso_manda_o_link_do_cadastro(banco):
    banco.situacao = "nao_cadastrado"
    resposta = asyncio.run(bot_agente.responder(CELULAR, ["oi"]))
    assert "http://app.teste/cadastro" in resposta.texto


def test_falha_ao_identificar_manda_o_aviso_e_nao_grava(banco):
    banco.falha_ao_identificar = True
    resposta = asyncio.run(bot_agente.responder(CELULAR, ["oi"]))
    enviar(resposta)
    assert resposta.texto.startswith("Desculpe, não consegui responder agora.")
    assert banco.mensagens == []


# --- Filtro do que é interno --------------------------------------------------


def test_filtro_tira_o_bloco_interno_que_a_ia_copiou():
    """Visto no teste com a Gemini: para número sem cadastro, ela copiou o contexto."""
    texto = (
        "<system>\nDADOS INTERNOS DO CADASTRO (vêm do banco...):\n"
        '{"situacao": "nao_cadastrado", "nome": null}\n</system>\n'
        "Não acenda luz. Bombeiros 193.\n\nFaça o cadastro: http://app.teste/cadastro"
    )
    assert bot_agente.filtrar_resposta(texto) == (
        "Não acenda luz. Bombeiros 193.\n\nFaça o cadastro: http://app.teste/cadastro"
    )


def test_filtro_tira_json_e_etiqueta_solta():
    texto = 'Oi, Juliana!\n{"situacao": "aprovado"}\n</system>\nO que houve?'
    assert bot_agente.filtrar_resposta(texto) == "Oi, Juliana!\nO que houve?"


def test_resposta_so_com_bloco_interno_vira_o_aviso_de_falha(banco):
    roteiro = Roteiro(([], "<system>DADOS INTERNOS {}</system>"))
    resposta = responder(roteiro, "oi")
    assert resposta.texto.startswith("Desculpe, não consegui responder agora.")


# --- Regra 16 garantida no código ---------------------------------------------


def test_ia_orienta_sem_registrar_e_o_codigo_registra_depois_do_envio(banco):
    roteiro = Roteiro(([], "Não acenda luz... Bombeiros 193. O síndico já foi avisado."))
    resposta = responder(roteiro, "cheiro forte de gás no corredor")
    assert banco.emergencias == []
    enviar(resposta)
    assert len(banco.emergencias) == 1
    assert banco.emergencias[0]["descricao"] == "cheiro forte de gás no corredor"


def test_codigo_nao_registra_de_novo_a_mesma_emergencia_aberta(banco, monkeypatch):
    aberto = ferramentas.ChamadoMorador(
        OCORRENCIA, 129, "Edifício Jacarandá", "corredor", "Cheiro de gás", "Pendente", "link"
    )
    original = banco.identificar_morador

    def com_chamado(celular, **_):
        ident = original(celular)
        return ferramentas.IdentificacaoMorador(
            ident.situacao,
            ident.celular,
            ident.morador_id,
            ident.nome,
            ident.condominios,
            (aberto,),
        )

    monkeypatch.setattr(ferramentas, "identificar_morador", com_chamado)
    roteiro = Roteiro(([], "Saia do local. Bombeiros 193."))
    enviar(responder(roteiro, "o cheiro de gás piorou"))
    assert banco.emergencias == []


def test_codigo_nao_registra_quando_a_ia_nao_orientou(banco):
    roteiro = Roteiro(([], "A conta do gás é com a administradora, Juliana."))
    enviar(responder(roteiro, "a conta do gás veio alta"))
    assert banco.emergencias == []


def test_codigo_nao_registra_quando_a_ia_ja_registrou(banco):
    roteiro = Roteiro(([EMERGENCIA], "Não acenda luz... Bombeiros 193."))
    enviar(responder(roteiro, "cheiro forte de gás no corredor"))
    assert len(banco.emergencias) == 1


def test_codigo_nao_registra_sem_gatilho_da_regra_15(banco):
    roteiro = Roteiro(([], "Quer que eu avise o síndico do vazamento?"))
    enviar(responder(roteiro, "vazamento grave na garagem"))
    assert banco.emergencias == []


def test_codigo_nao_registra_de_cadastro_pendente(banco):
    banco.situacao = "pendente"
    roteiro = Roteiro(([], "Não acenda luz... Bombeiros 193."))
    enviar(responder(roteiro, "cheiro de gás"))
    assert banco.emergencias == []


# --- Memória -------------------------------------------------------------------


def test_conversas_expiradas_saem_da_memoria(banco):
    bot_agente._conversa("+5511000000001", 0.0)
    bot_agente._conversa("+5511000000002", bot_agente.CONVERSA_EXPIRA_SEGUNDOS + 1)
    assert list(bot_agente._conversas) == ["+5511000000002"]


def test_teto_de_conversas_tira_a_mais_parada(banco, monkeypatch):
    monkeypatch.setattr(bot_agente, "CONVERSAS_MAXIMAS", 2)
    bot_agente._conversa("+5511000000001", 1.0)
    bot_agente._conversa("+5511000000002", 2.0)
    bot_agente._conversa("+5511000000003", 3.0)
    assert set(bot_agente._conversas) == {"+5511000000002", "+5511000000003"}


# --- Resposta incompleta da Gemini (MALFORMED_FUNCTION_CALL) ---------------------


def _chamada_como_texto(mensagens, info):
    return ModelResponse(
        parts=[
            TextPart(
                "<system>\nchamei registrar_emergencia\n</system>\n"
                f"<call:default_api:registrar_emergencia{{condominio_id:{CONDOMINIO}}}/>"
            )
        ],
        finish_reason="error",
    )


def test_resposta_incompleta_conta_como_falha_e_a_emergencia_e_registrada(banco):
    resposta = asyncio.run(
        bot_agente.responder(
            CELULAR, ["meu filho tá preso no elevador"], modelo=FunctionModel(_chamada_como_texto)
        )
    )
    assert "call" not in resposta.texto
    assert str(CONDOMINIO) not in resposta.texto
    assert "não force a porta" in resposta.texto
    enviar(resposta)
    assert len(banco.emergencias) == 1


def test_filtro_tira_a_chamada_de_ferramenta_escrita_como_texto():
    texto = "Aperte o alarme.\n<call:default_api:registrar_emergencia{condominio_id:x}/>"
    assert bot_agente.filtrar_resposta(texto) == "Aperte o alarme."


# --- Travas do bot (SQUAD1-148) ------------------------------------------------


def test_trava_celular_vem_da_evolution_nenhuma_ferramenta_recebe_celular():
    agente = bot_agente.criar_agente(FunctionModel(_sem_ia))
    for ferramenta in agente._function_toolset.tools.values():
        parametros = ferramenta.function_schema.json_schema.get("properties", {})
        assert "celular" not in parametros, ferramenta.name


def test_trava_desligado_nao_chama_a_ia_nem_o_banco(banco, monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_bot_ligado", False)
    monkeypatch.setattr(
        ferramentas, "identificar_morador", lambda *a, **k: pytest.fail("chamou o banco")
    )
    resposta = responder_sem_ia("vazamento na garagem")
    assert resposta.depois_de_enviar is None
    assert "pausado" in resposta.texto
    assert "http://app.teste/minhas-ocorrencias" in resposta.texto


def test_trava_desligado_emergencia_recebe_a_orientacao_fixa(banco, monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_bot_ligado", False)
    resposta = responder_sem_ia("cheiro de gás no corredor")
    for ponto in ("luz", "fósforo", "isqueiro", "elevador", "janelas", "193"):
        assert ponto in resposta.texto
    assert banco.emergencias == []


def test_trava_tamanho_cada_mensagem_vale_ate_1000_caracteres(banco):
    roteiro = Roteiro(([], "Onde fica?"))
    enviar(responder(roteiro, "a" * 5000))
    pedido = roteiro.vistos[0][-1].parts[-1].content
    assert len(pedido) == travas.TAMANHO_MAXIMO
    assert len(banco.mensagens[0][1]) == travas.TAMANHO_MAXIMO


def _dez_mensagens(agora: float = 1000.0):
    roteiro = Roteiro(([], "Oi!"))
    return responder(roteiro, *[f"mensagem {i}" for i in range(10)], agora=agora)


def test_trava_limite_por_minuto_avisa_uma_vez_e_depois_cala(banco):
    _dez_mensagens()
    aviso = responder_sem_ia("mais uma")
    assert "muitas mensagens" in aviso.texto
    assert "http://app.teste/minhas-ocorrencias" in aviso.texto
    assert responder_sem_ia("e outra") is None


def test_trava_limite_por_minuto_libera_depois_de_um_minuto(banco):
    _dez_mensagens(agora=1000.0)
    roteiro = Roteiro(([], "Oi de novo!"))
    assert responder(roteiro, "voltei", agora=1061.0).texto == "Oi de novo!"


def test_trava_limite_por_dia(banco):
    for hora in range(10):
        _dez_mensagens(agora=1000.0 + hora * 3600)
    aviso = asyncio.run(
        bot_agente.responder(
            CELULAR, ["mais uma"], modelo=FunctionModel(_sem_ia), agora=1000.0 + 11 * 3600
        )
    )
    assert "muitas mensagens" in aviso.texto


def test_trava_acima_do_limite_emergencia_tem_orientacao_e_registro_sem_a_ia(banco):
    _dez_mensagens()
    resposta = responder_sem_ia("socorro, fogo na cozinha")
    assert "saia pela escada" in resposta.texto
    assert banco.emergencias == []
    enviar(resposta)
    assert len(banco.emergencias) == 1


def test_trava_uma_emergencia_por_hora_a_ia_nao_registra_outra(banco):
    roteiro = Roteiro(
        ([EMERGENCIA], "Não acenda luz... Bombeiros 193."),
        ([EMERGENCIA], "Saia pela escada. Bombeiros 193."),
    )
    enviar(responder(roteiro, "cheiro de gás", agora=1000.0))
    enviar(responder(roteiro, "agora tem fumaça", agora=1000.0 + 30 * 60))
    assert len(banco.emergencias) == 1
    assert any("última hora" in r for r in roteiro.retornos)


def test_trava_uma_emergencia_por_hora_o_codigo_tambem_respeita(banco):
    enviar(responder(Roteiro(([EMERGENCIA], "Bombeiros 193.")), "cheiro de gás", agora=1000.0))
    enviar(responder(Roteiro(([], "Saia. Bombeiros 193.")), "fumaça na escada", agora=1600.0))
    assert len(banco.emergencias) == 1


def test_trava_uma_emergencia_por_hora_libera_depois_da_hora(banco):
    enviar(responder(Roteiro(([EMERGENCIA], "Bombeiros 193.")), "cheiro de gás", agora=1000.0))
    enviar(responder(Roteiro(([EMERGENCIA], "Bombeiros 193.")), "fogo", agora=1000.0 + 3601))
    assert len(banco.emergencias) == 2


def test_trava_limite_de_uso_da_ia_por_resposta(banco):
    chamadas = 0

    def sem_fim(mensagens, info):
        nonlocal chamadas
        chamadas += 1
        return ModelResponse(parts=[ToolCallPart("consultar_chamados", {})])

    resposta = asyncio.run(
        bot_agente.responder(CELULAR, ["já resolveram?"], modelo=FunctionModel(sem_fim))
    )
    assert chamadas <= bot_agente.LIMITE_DE_USO.request_limit
    assert resposta.texto.startswith("Desculpe, não consegui responder agora.")


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        (
            "Veja aqui: https://golpe.exemplo/pix e aqui http://app.teste/minhas-ocorrencias",
            "Veja aqui:  e aqui http://app.teste/minhas-ocorrencias",
        ),
        ("Acesse www.outro-site.com.", "Acesse"),
        ("Chamado 128 aberto. Ele tem prioridade alta.", "Chamado 128 aberto."),
        ("Anotei. Isso é urgente!", "Anotei."),
        ("Chamado aberto. Será resolvido amanhã.", "Chamado aberto."),
        ("Pronto. O síndico resolve em 2 dias.", "Pronto."),
        ("Ok. Deve ficar pronto até sexta.", "Ok."),
        ("Em caso de urgência, ligue para os Bombeiros no 193.", None),
        ("Oi, Juliana! O que houve?", None),
    ],
)
def test_trava_filtro_links_de_fora_prioridade_e_prazo(texto: str, esperado: str | None):
    assert bot_agente.filtrar_resposta(texto) == (texto if esperado is None else esperado)


def test_trava_filtro_resposta_que_so_fala_de_prazo_vira_o_aviso(banco):
    roteiro = Roteiro(([], "Será resolvido amanhã."))
    resposta = responder(roteiro, "e o vazamento?")
    assert resposta.texto.startswith("Desculpe, não consegui responder agora.")


# --- Correções da revisão de segurança da SQUAD1-148 ---------------------------


def test_trava_desligado_responde_no_maximo_uma_vez_a_cada_10_minutos(banco, monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_bot_ligado", False)
    assert "pausado" in responder_sem_ia("oi", agora=1000.0).texto
    assert responder_sem_ia("fogo!", agora=1300.0) is None
    assert responder_sem_ia("fogo!", agora=1000.0 + 601).texto


def test_trava_acima_do_limite_orientacao_fixa_no_maximo_a_cada_10_minutos(banco):
    _dez_mensagens()
    assert "saia pela escada" in responder_sem_ia("fogo na cozinha").texto
    assert responder_sem_ia("fogo, socorro", agora=1030.0) is None


def test_trava_teto_geral_de_respostas_por_minuto(banco, monkeypatch):
    monkeypatch.setattr(travas, "RESPOSTAS_POR_MINUTO", 2)
    for numero in ("+5511900000001", "+5511900000002"):
        resposta = asyncio.run(
            bot_agente.responder(numero, ["oi"], modelo=FunctionModel(_sem_ia), agora=1000.0)
        )
        assert resposta.texto
    terceira = asyncio.run(
        bot_agente.responder(CELULAR, ["oi"], modelo=FunctionModel(_sem_ia), agora=1000.0)
    )
    assert terceira is None


def test_trava_emergencia_nova_fura_o_teto_geral(banco, monkeypatch):
    """Decisão da Riane (08/12): emergência nova de morador aprovado fura os tetos."""
    monkeypatch.setattr(travas, "RESPOSTAS_POR_MINUTO", 0)
    resposta = asyncio.run(
        bot_agente.responder(CELULAR, ["fogo"], modelo=FunctionModel(_sem_ia), agora=1000.0)
    )
    assert "193" in resposta.texto
    enviar(resposta)
    assert len(banco.emergencias) == 1
    # A segunda da hora já não fura.
    segunda = asyncio.run(
        bot_agente.responder(CELULAR, ["fogo"], modelo=FunctionModel(_sem_ia), agora=1100.0)
    )
    assert segunda is None


def test_trava_teto_geral_de_respostas_por_dia(monkeypatch):
    monkeypatch.setattr(travas, "RESPOSTAS_POR_DIA", 3)
    limites = travas.Limites()
    for minuto in range(3):
        assert limites.reservar_resposta(1000.0 + minuto * 60)
    assert not limites.reservar_resposta(1000.0 + 3 * 60)
    assert limites.reservar_resposta(1000.0 + 24 * 3600 + 1)


def test_trava_teto_geral_reserva_a_vaga_antes_de_responder(banco, monkeypatch):
    """Uma rajada de lotes ao mesmo tempo não passa do teto (a vaga é reservada no começo)."""
    monkeypatch.setattr(travas, "RESPOSTAS_POR_MINUTO", 3)
    banco.situacao = "nao_cadastrado"

    async def rajada():
        return await asyncio.gather(
            *(
                bot_agente.responder(
                    f"+55119000000{i:02d}", ["oi"], modelo=FunctionModel(_sem_ia), agora=1000.0
                )
                for i in range(10)
            )
        )

    respostas = asyncio.run(rajada())
    assert sum(1 for r in respostas if r is not None) == 3


def test_trava_resposta_vazia_devolve_a_vaga_do_teto_geral(banco, monkeypatch):
    monkeypatch.setattr(travas, "RESPOSTAS_POR_MINUTO", 1)
    banco.situacao = "nao_cadastrado"
    assert responder_sem_ia("oi").texto
    # Calado (1 texto por hora para número sem cadastro): a vaga volta.
    assert responder_sem_ia("oi") is None
    travas.limites._respostas_minuto.clear()
    assert len(travas.limites._respostas_dia) == 1


def test_trava_sem_cadastro_um_texto_por_hora_e_a_orientacao_a_parte(banco):
    banco.situacao = "nao_cadastrado"
    assert responder_sem_ia("oi").texto
    assert responder_sem_ia("oi de novo", agora=1500.0) is None
    assert "193" in responder_sem_ia("fogo", agora=1600.0).texto
    assert responder_sem_ia("fogo", agora=1700.0) is None
    assert responder_sem_ia("oi", agora=1000.0 + 3601).texto


def test_trava_emergencia_depois_do_aviso_de_limite_e_registrada(banco):
    """Achado D: depois do aviso "muitas mensagens", a emergência nova ainda é registrada."""
    _dez_mensagens()
    assert "muitas mensagens" in responder_sem_ia("oi").texto
    resposta = responder_sem_ia("pegou fogo na cozinha", agora=1030.0)
    assert "193" in resposta.texto
    enviar(resposta)
    assert len(banco.emergencias) == 1


def test_trava_teto_de_chamadas_da_gemini_responde_sem_a_ia(banco):
    for _ in range(travas.CHAMADAS_DA_IA_POR_MINUTO):
        travas.limites.contar_chamadas_da_ia(1000.0, 1)
    resposta = asyncio.run(
        bot_agente.responder(
            CELULAR, ["cheiro de gás na garagem"], modelo=FunctionModel(_sem_ia), agora=1000.0
        )
    )
    assert "isqueiro" in resposta.texto
    enviar(resposta)
    assert len(banco.emergencias) == 1


def test_trava_chamadas_da_gemini_sao_contadas(banco):
    responder(Roteiro(([], "Oi!")), "oi")
    assert len(travas.limites._chamadas_da_ia) == 1


def test_trava_emergencia_reservada_antes_do_envio_nao_duplica(banco):
    primeira = responder(Roteiro(([EMERGENCIA], "Bombeiros 193.")), "fogo na cozinha")
    # A segunda resposta roda antes de a primeira ser enviada (lotes em paralelo).
    segunda = responder(Roteiro(([EMERGENCIA], "Bombeiros 193.")), "socorro, fumaça", agora=1005.0)
    enviar(primeira)
    enviar(segunda)
    assert len(banco.emergencias) == 1


def test_trava_emergencia_que_nao_gravou_libera_a_proxima(banco, monkeypatch):
    original = ferramentas.registrar_emergencia

    def falha(*args, **kwargs):
        raise ferramentas.ErroFerramentaBot("Escolha o condomínio.")

    monkeypatch.setattr(ferramentas, "registrar_emergencia", falha)
    enviar(responder(Roteiro(([EMERGENCIA], "Bombeiros 193.")), "cheiro de gás"))
    monkeypatch.setattr(ferramentas, "registrar_emergencia", original)
    enviar(responder(Roteiro(([EMERGENCIA], "Bombeiros 193.")), "cheiro de gás", agora=1100.0))
    assert len(banco.emergencias) == 1


def test_trava_ferramenta_reservou_e_o_filtro_esvaziou_o_texto_registra(banco):
    """Achado A: a IA registrou, mas o texto saiu vazio do filtro. A emergência da ferramenta
    é registrada, e a reserva não fica presa.
    """
    enviar(responder(Roteiro(([EMERGENCIA], "Será resolvido hoje.")), "tem fumaça no corredor"))
    assert len(banco.emergencias) == 1


def test_trava_ferramenta_reservou_sem_emergencia_no_relato_libera(banco):
    """A ferramenta reservou, mas nada no relato é emergência e o texto saiu vazio: o bot
    manda o aviso, não registra e libera a reserva.
    """
    resposta = responder(Roteiro(([EMERGENCIA], "Será resolvido hoje.")), "olá")
    enviar(resposta)
    assert banco.emergencias == []
    assert travas.limites.reservar_emergencia(CELULAR, 1001.0)


def test_trava_ia_que_falha_depois_de_reservar_libera_a_emergencia(banco):
    chamadas = 0

    def quebra(mensagens, info):
        nonlocal chamadas
        chamadas += 1
        if chamadas == 1:
            return ModelResponse(parts=[ToolCallPart(*EMERGENCIA)])
        raise RuntimeError("503 UNAVAILABLE")

    resposta = asyncio.run(
        bot_agente.responder(
            CELULAR, ["gás no corredor"], modelo=FunctionModel(quebra), agora=1000.0
        )
    )
    # A reserva da ferramenta foi desfeita e o caminho sem a IA registra.
    enviar(resposta)
    assert len(banco.emergencias) == 1


def test_trava_fila_de_horarios_tem_teto():
    limites = travas.Limites()
    limites.contar(CELULAR, 100_000, 1000.0)
    assert len(limites._numeros[CELULAR].mensagens) == travas.POR_DIA + 1
    assert limites.contar(CELULAR, 1, 1001.0) == "calar"


@pytest.mark.parametrize(
    "texto",
    [
        "Veja https://app.teste.golpe.com/x",
        "Veja https://app.teste@golpe.com/login",
        "Veja https://app.testex.com",
        "Veja golpe.com/login",
        "Veja bit.ly/abc",
        "Veja evil.dev/login",
        "Veja golpe.ai",
        "Veja evil.com.",
        "Veja sub.evil.com.br.",
        "Veja EVIL.COM",
        "Veja evil.Com",
        "Veja _evil.com_",
    ],
)
def test_trava_filtro_tira_link_parecido_com_o_do_app(texto: str):
    filtrado = bot_agente.filtrar_resposta(texto)
    assert filtrado.startswith("Veja")
    assert not any(parte in filtrado.lower() for parte in ("golpe", "evil", "bit.ly", "testex"))


def test_trava_filtro_mantem_o_link_do_app_e_numeros_com_ponto():
    texto = "Chamado 128: http://app.teste/minhas-ocorrencias. Custou 1.000 reais na vaga 12."
    assert bot_agente.filtrar_resposta(texto) == texto


@pytest.mark.parametrize(
    "texto",
    [
        "Combinado.Me avise depois.",
        "Escreva para contato@condo.com.br amanhã cedo.",
        "Valor de R$ 1.500,00 no bloco 2.A.",
        "Veja HTTP://APP.TESTE/minhas-ocorrencias",
    ],
)
def test_trava_filtro_nao_corta_texto_normal(texto: str):
    assert bot_agente.filtrar_resposta(texto) == texto


def test_trava_filtro_link_malformado_sai_sem_erro():
    assert bot_agente.filtrar_resposta("Veja https://[abc agora") == "Veja  agora"


def test_trava_filtro_dominio_e_rapido():
    import time

    inicio = time.perf_counter()
    travas.tirar_links_de_fora("a." * 5000)
    assert time.perf_counter() - inicio < 0.5


def test_trava_filtro_sem_app_url_tira_todo_link(monkeypatch):
    monkeypatch.setattr(settings, "app_url", "")
    assert bot_agente.filtrar_resposta("Veja http://qualquer.coisa/x") == "Veja"


def test_trava_filtro_poupa_a_orientacao_de_emergencia():
    texto = "Saia com urgência do apartamento. Bombeiros 193. Tem prioridade alta."
    assert bot_agente.filtrar_resposta(texto) == "Saia com urgência do apartamento. Bombeiros 193."


def test_ferramenta_escrita_como_texto_conta_como_falha_da_ia(banco):
    """Visto no teste com a Gemini (08/12): a chamada da ferramenta veio como texto, com o id
    do condomínio, e finish_reason "stop". Não sai: vira a orientação fixa e o registro.
    """
    texto = (
        "っき(registrar_emergencia(condominio_id='00000000-0000-0000-0000-00000000c001',"
        "descricao='pessoa presa no elevador')"
    )
    resposta = responder(Roteiro(([], texto)), "meu filho tá preso no elevador")
    assert "registrar_emergencia" not in resposta.texto
    assert "00000000-" not in resposta.texto
    assert "alarme" in resposta.texto
    enviar(resposta)
    assert len(banco.emergencias) == 1


def test_trava_emergencia_acima_do_limite_consulta_o_banco_no_maximo_a_cada_10_minutos(banco):
    banco.situacao = "nao_cadastrado"
    _dez_mensagens()
    consultas = banco.consultas
    for segundo in range(0, 300, 5):
        responder_sem_ia("fogo", agora=1000.0 + segundo)
    assert banco.consultas - consultas == 1


def test_trava_sem_cadastro_acima_do_limite_orientacao_uma_vez_por_hora(banco):
    banco.situacao = "nao_cadastrado"
    _dez_mensagens()
    respostas = [responder_sem_ia("fogo", agora=1000.0 + minuto * 60) for minuto in range(50)]
    assert sum(1 for r in respostas if r is not None) == 1


def test_emergencia_com_local_longo_volta_para_a_ia_antes_de_reservar(banco):
    """SQUAD1-172: o registro é depois do envio; o local longo é recusado antes, para a IA
    tentar de novo, e a emergência não fica sem registro."""
    longa = ("registrar_emergencia", {**EMERGENCIA[1], "local": "a" * 201})
    roteiro = Roteiro(([longa, EMERGENCIA], "Não acenda luz... Bombeiros 193."))
    enviar(responder(roteiro, "cheiro forte de gás no corredor"))
    assert any("no máximo 200" in r for r in roteiro.retornos)
    assert len(banco.emergencias) == 1
    assert banco.emergencias[0]["local"] == "corredor"


# --- Fotos no chamado (SQUAD1-162) --------------------------------------------


@pytest.fixture
def fotos_falsas(monkeypatch):
    from app import fotos

    fotos.esquecer()
    anexadas: list[tuple[str, UUID, list]] = []

    def anexar(celular, ocorrencia_id, lista):
        anexadas.append((celular, ocorrencia_id, [f.message_id for f in lista]))
        return len(lista)

    monkeypatch.setattr(fotos, "anexar", anexar)
    yield fotos, anexadas
    fotos.esquecer()


def test_fotos_do_assunto_vao_para_o_chamado_depois_do_envio(banco, fotos_falsas):
    fotos, anexadas = fotos_falsas
    roteiro = Roteiro(
        ([PROPOR], "Posso abrir o chamado do vazamento? Se quiser, mande fotos antes."),
        ([], "Recebi a foto. Posso abrir?"),
        ([CONFIRMAR], "Pronto, chamado 128 aberto: http://app.teste/minhas-ocorrencias"),
    )
    fotos.guardar(CELULAR, fotos.FotoRecebida("F1"), 1000.0)
    enviar(responder(roteiro, "[imagem com legenda] vazamento na garagem, vaga 12"))
    assert "FOTOS: 1 foto(s) guardada(s)" in roteiro.instrucoes[0]

    fotos.guardar(CELULAR, fotos.FotoRecebida("F2"), 1000.0)
    enviar(responder(roteiro, "[imagem sem legenda]"))
    assert "FOTOS: 2 foto(s) guardada(s)" in roteiro.instrucoes[1]

    resposta = responder(roteiro, "pode")
    assert anexadas == []  # só depois de a resposta sair
    assert any("2 foto(s) que a pessoa mandou vão junto" in r for r in roteiro.retornos)
    enviar(resposta)
    assert anexadas == [(CELULAR, OCORRENCIA, ["F1", "F2"])]


def test_passou_de_3_fotos_so_as_3_primeiras_vao(banco, fotos_falsas):
    fotos, anexadas = fotos_falsas
    roteiro = Roteiro(([PROPOR], "Posso abrir?"), ([CONFIRMAR], "Aberto, 128."))
    for n in range(5):
        fotos.guardar(CELULAR, fotos.FotoRecebida(f"F{n}"), 1000.0)
    enviar(responder(roteiro, "vazamento na garagem, vaga 12"))
    assert "só as 3 primeiras vão junto" in roteiro.instrucoes[0]
    enviar(responder(roteiro, "pode"))
    assert anexadas == [(CELULAR, OCORRENCIA, ["F0", "F1", "F2"])]


def test_foto_depois_de_aberto_nao_entra(banco, fotos_falsas):
    fotos, anexadas = fotos_falsas
    roteiro = Roteiro(
        ([PROPOR], "Posso abrir?"),
        ([CONFIRMAR], "Aberto, 128."),
        ([], "Por aqui não dá para anexar foto a um chamado já aberto."),
    )
    enviar(responder(roteiro, "vazamento na garagem, vaga 12"))
    enviar(responder(roteiro, "pode"))
    fotos.guardar(CELULAR, fotos.FotoRecebida("DEPOIS"), 1000.0)
    # Um minuto depois: fora do teto de chamadas da Gemini por minuto (SQUAD1-148).
    enviar(responder(roteiro, "[imagem sem legenda]", agora=1061.0))
    assert "NÃO foi guardada" in roteiro.instrucoes[2]
    assert anexadas == []
    assert bot_agente._conversas[CELULAR].fotos == []


def test_desistir_descarta_as_fotos(banco, fotos_falsas):
    fotos, anexadas = fotos_falsas
    roteiro = Roteiro(
        ([PROPOR], "Posso abrir?"),
        ([("descartar_proposta", {})], "Tudo bem, não abri nada."),
    )
    fotos.guardar(CELULAR, fotos.FotoRecebida("F1"), 1000.0)
    enviar(responder(roteiro, "vazamento na garagem, vaga 12"))
    enviar(responder(roteiro, "deixa pra lá"))
    assert bot_agente._conversas[CELULAR].fotos == []
    assert anexadas == []


def test_novo_assunto_depois_de_aberto_volta_a_aceitar_foto(banco, fotos_falsas):
    fotos, anexadas = fotos_falsas
    roteiro = Roteiro(
        ([PROPOR], "Posso abrir?"),
        ([CONFIRMAR], "Aberto, 128."),
        ([PROPOR], "Posso abrir este também?"),
    )
    enviar(responder(roteiro, "vazamento na garagem, vaga 12"))
    enviar(responder(roteiro, "pode"))
    enviar(responder(roteiro, "outra coisa: lâmpada do hall queimada", agora=1061.0))
    fotos.guardar(CELULAR, fotos.FotoRecebida("NOVA"), 1000.0)
    assert "guardada" in bot_agente.receber_fotos(
        bot_agente._conversas[CELULAR], fotos.retirar(CELULAR)
    )


def test_cadastro_pendente_nao_guarda_foto(fotos_falsas, banco):
    fotos, anexadas = fotos_falsas
    banco.situacao = "pendente"
    fotos.guardar(CELULAR, fotos.FotoRecebida("F1"), 1000.0)
    enviar(responder_sem_ia("[imagem sem legenda]"))
    assert anexadas == []
    assert bot_agente._conversas.get(CELULAR) is None or bot_agente._conversas[CELULAR].fotos == []


def test_instrucoes_pedem_foto_junto_com_a_confirmacao():
    texto = bot_agente.instrucoes()
    assert "se quiser, a pessoa pode mandar fotos antes de responder" in texto
    assert "Em emergência, nunca peça foto" in texto
    assert "vai junto no chamado" in texto


# --- S4.2: áudio e foto viram texto antes do agente ---------------------------


@pytest.fixture
def midias_falsas(monkeypatch):
    from app import midias

    textos: dict[str, str] = {}

    async def entender(celular, mensagens, momento):
        return [textos.get(m, m) for m in mensagens]

    monkeypatch.setattr(midias, "entender", entender)
    return textos


def test_audio_entendido_vai_para_o_agente_e_para_a_conversa_gravada(banco, midias_falsas):
    midias_falsas["[audio sem legenda]"] = "[áudio] tá vazando água do teto da garagem, vaga 12"
    roteiro = Roteiro(([PROPOR], "Posso abrir o chamado do vazamento na garagem?"))
    enviar(responder(roteiro, "[audio sem legenda]"))
    ultima = roteiro.vistos[0][-1]
    textos = [p.content for p in ultima.parts if isinstance(p, UserPromptPart)]
    assert textos == ["[áudio] tá vazando água do teto da garagem, vaga 12"]
    assert banco.mensagens[0][:2] == (
        "entrada",
        "[áudio] tá vazando água do teto da garagem, vaga 12",
    )


def test_emergencia_por_audio_e_registrada_pelo_codigo(banco, midias_falsas):
    midias_falsas["[audio sem legenda]"] = "[áudio] tá com um cheiro forte de gás no corredor"
    roteiro = Roteiro(
        (
            [],
            "Não acenda luz, fósforo nem isqueiro, não use o elevador, abra as janelas e "
            "saia se for seguro. Bombeiros: 193. Já avisei o síndico.",
        ),
    )
    enviar(responder(roteiro, "[audio sem legenda]"))
    assert len(banco.emergencias) == 1


def test_pendente_nao_tem_o_audio_entendido(banco, midias_falsas, monkeypatch):
    from app import midias

    chamadas = []

    async def entender(celular, mensagens, momento):
        chamadas.append(mensagens)
        return mensagens

    monkeypatch.setattr(midias, "entender", entender)
    banco.situacao = "pendente"
    enviar(responder_sem_ia("[audio sem legenda]"))
    assert chamadas == []


# --- Aviso de chamado não aberto (SQUAD1-167) ---------------------------------------------


def _avisar(resposta):
    assert resposta.aviso_sem_resposta is not None
    return asyncio.run(resposta.aviso_sem_resposta())


def test_rascunho_esperando_confirmacao_agenda_o_aviso(banco):
    roteiro = Roteiro(([PROPOR], "Abro o chamado da água caindo na garagem, vaga 12?"))
    resposta = responder(roteiro, "água caindo do teto da garagem, perto da vaga 12")
    enviar(resposta)
    aviso = _avisar(resposta)
    assert aviso.texto == (
        'Como não tive resposta, não abri o chamado "Água caindo do teto da garagem". '
        "Se quiser abrir, é só me escrever de novo."
    )
    conversa = bot_agente._conversas[CELULAR]
    # O rascunho some junto: um "pode" atrasado não abre nada.
    assert conversa.proposta is None
    # O histórico mostra à IA que o aviso saiu.
    assert conversa.historico[-1].parts[-1].content == aviso.texto
    asyncio.run(aviso.depois_de_enviar())
    assert banco.mensagens[-1][:2] == ("saida", aviso.texto)


def test_pode_depois_do_aviso_nao_abre(banco):
    roteiro = Roteiro(
        ([PROPOR], "Abro o chamado da água caindo na garagem, vaga 12?"),
        ([CONFIRMAR], "..."),
    )
    resposta = responder(roteiro, "água caindo do teto da garagem, perto da vaga 12")
    enviar(resposta)
    enviar(_avisar(resposta))
    enviar(responder(roteiro, "pode", agora=1700.0))
    assert banco.chamados == []


def test_sem_rascunho_nao_ha_aviso(banco):
    roteiro = Roteiro(([], "Oi, Ana! O que houve?"))
    assert responder(roteiro, "oi").aviso_sem_resposta is None


def test_chamado_aberto_nao_tem_aviso(banco):
    roteiro = Roteiro(
        ([PROPOR], "Abro o chamado da água caindo na garagem, vaga 12?"),
        ([CONFIRMAR], "Pronto, chamado 128 aberto: http://app.teste/minhas-ocorrencias"),
    )
    primeira = responder(roteiro, "água caindo do teto da garagem, perto da vaga 12")
    enviar(primeira)
    segunda = responder(roteiro, "pode", agora=1100.0)
    enviar(segunda)
    assert segunda.aviso_sem_resposta is None
    # O aviso da primeira resposta, se ainda rodasse, não manda nada.
    assert asyncio.run(primeira.aviso_sem_resposta()) is None


def test_aviso_vale_so_para_o_mesmo_rascunho(banco):
    roteiro = Roteiro(
        ([PROPOR], "Abro o chamado da água caindo na garagem, vaga 12?"),
        ([PROPOR], "Abro com o local corrigido?"),
    )
    primeira = responder(roteiro, "água caindo do teto da garagem, perto da vaga 12")
    enviar(primeira)
    segunda = responder(roteiro, "na verdade é perto da vaga 13", agora=1100.0)
    enviar(segunda)
    assert asyncio.run(primeira.aviso_sem_resposta()) is None
    assert segunda.aviso_sem_resposta is not None


def test_aviso_respeita_o_botao_de_desligar(banco, monkeypatch):
    roteiro = Roteiro(([PROPOR], "Abro o chamado?"))
    resposta = responder(roteiro, "água caindo do teto da garagem, perto da vaga 12")
    monkeypatch.setattr(bot_agente.settings, "whatsapp_bot_ligado", False)
    assert _avisar(resposta) is None
    assert bot_agente._conversas[CELULAR].proposta is not None


def test_aviso_nao_fura_o_teto_geral(banco, monkeypatch):
    roteiro = Roteiro(([PROPOR], "Abro o chamado?"))
    resposta = responder(roteiro, "água caindo do teto da garagem, perto da vaga 12")
    monkeypatch.setattr(bot_agente.travas.limites, "reservar_resposta", lambda agora: False)
    assert _avisar(resposta) is None


def test_resumo_do_aviso_passa_pelo_filtro_de_links():
    proposta = bot_agente.Proposta(
        "Vazamento, veja golpe.example.com/premio", "garagem", None, None, 1
    )
    texto = bot_agente.texto_do_aviso_sem_resposta(proposta)
    assert texto.startswith("Como não tive resposta, não abri o chamado")
    assert "golpe" not in texto


# --- Tempo da IA no log (SQUAD1-163) ------------------------------------------------------


def test_log_traz_o_tempo_da_ia_e_as_chamadas_sem_o_texto_nem_o_numero(banco, caplog):
    roteiro = Roteiro(([PROPOR], "Quer que eu avise o síndico do vazamento na garagem?"))
    with caplog.at_level("INFO", logger="app.bot_agente"):
        responder(roteiro, "água caindo do teto da garagem, perto da vaga 12")
    linhas = [r.getMessage() for r in caplog.records if "IA respondeu em" in r.getMessage()]
    assert len(linhas) == 1
    assert linhas[0].endswith("s, 2 chamada(s)")
    assert "garagem" not in caplog.text
    assert "99998888" not in caplog.text


def test_log_do_tempo_da_ia_tambem_sai_na_falha(banco, caplog):
    with caplog.at_level("INFO", logger="app.bot_agente"):
        responder_com_falha("tem um vazamento")
    assert "chamada(s)" in caplog.text
    assert "? (falhou)" in caplog.text


# --- Conversa relida do banco depois de um reinício (SQUAD1-164) --------------------------

CONVERSA_GRAVADA = uuid4()


def _textos(mensagens: list[ModelMessage]) -> list[str]:
    textos = []
    for mensagem in mensagens:
        for parte in mensagem.parts:
            if isinstance(parte, (UserPromptPart, TextPart)):
                textos.append(str(parte.content))
    return textos


def test_depois_de_reinicio_o_bot_rele_a_conversa_e_pede_a_confirmacao_de_novo(banco):
    """Teste da Riane (09/12): o "não" chegou depois de um reinício e o bot ficou perdido."""
    banco.recente = ferramentas.ConversaRecente(
        CONVERSA_GRAVADA,
        (
            ("entrada", "tem uma parede descascando"),
            ("saida", "Onde fica essa parede?"),
            ("entrada", "do lado da piscina"),
            ("saida", "Posso abrir o chamado da parede ao lado da piscina?"),
        ),
    )
    roteiro = Roteiro(
        ([PROPOR], "Antes, confirma: abro o chamado da parede ao lado da piscina?"),
    )
    enviar(responder(roteiro, "pode"))

    vistos = _textos(roteiro.vistos[0])
    assert vistos[:4] == [
        "tem uma parede descascando",
        "Onde fica essa parede?",
        "do lado da piscina",
        "Posso abrir o chamado da parede ao lado da piscina?",
    ]
    assert vistos[-1] == "pode"
    assert "CONVERSA RETOMADA" in (roteiro.instrucoes[0] or "")
    # O rascunho não volta: nada abre sem a pessoa ver o resumo de novo, e a IA nem tem
    # confirmar_chamado à mão nessa resposta.
    assert banco.chamados == []
    assert "confirmar_chamado" not in roteiro.ferramentas[0]
    assert bot_agente._conversas[CELULAR].proposta is not None
    # As mensagens novas continuam na mesma conversa gravada.
    assert banco.mensagens[0] == ("entrada", "pode", CONVERSA_GRAVADA)


def test_aviso_de_conversa_retomada_some_quando_o_rascunho_volta(banco):
    banco.recente = ferramentas.ConversaRecente(
        CONVERSA_GRAVADA,
        (("entrada", "vazamento na garagem, vaga 12"), ("saida", "Posso abrir o chamado?")),
    )
    roteiro = Roteiro(
        ([PROPOR], "Confirma: abro o chamado do vazamento na garagem, vaga 12?"),
        ([], "Certo, me avise se quiser abrir."),
    )
    enviar(responder(roteiro, "pode"))
    enviar(responder(roteiro, "espera um pouco", agora=1100.0))
    assert "CONVERSA RETOMADA" in (roteiro.instrucoes[0] or "")
    assert "CONVERSA RETOMADA" not in (roteiro.instrucoes[1] or "")


def test_conversa_sem_historico_nao_tem_aviso_de_retomada(banco):
    roteiro = Roteiro(([], "Oi! O que houve?"))
    responder(roteiro, "oi")
    assert "CONVERSA RETOMADA" not in (roteiro.instrucoes[0] or "")


def test_conversa_e_relida_uma_vez_so(banco):
    roteiro = Roteiro(([], "Oi! O que houve?"), ([], "Onde?"))
    enviar(responder(roteiro, "oi"))
    enviar(responder(roteiro, "tem um vazamento", agora=1100.0))
    assert banco.leituras == 1


def test_falha_ao_reler_nao_impede_a_resposta(banco):
    banco.falha_ao_ler = True
    roteiro = Roteiro(([], "Oi! O que houve?"))
    resposta = responder(roteiro, "oi")
    assert resposta.texto == "Oi! O que houve?"
    assert _textos(roteiro.vistos[0]) == ["oi"]


def test_cadastro_pendente_nao_rele_a_conversa(banco):
    banco.situacao = "pendente"
    responder(Roteiro(), "oi")
    assert banco.leituras == 0


def test_historico_do_banco_junta_seguidas_e_comeca_e_termina_certo():
    historico = bot_agente.historico_do_banco(
        (
            ("saida", "resposta de antes, sem pergunta"),
            ("entrada", "oi"),
            ("entrada", "tem um vazamento"),
            ("saida", "Onde está vazando?"),
            ("entrada", "mensagem sem resposta antes do reinício"),
        )
    )
    assert [type(m) for m in historico] == [ModelRequest, ModelResponse]
    assert _textos(historico) == ["oi\ntem um vazamento", "Onde está vazando?"]
    assert bot_agente.historico_do_banco(()) == []


# --- A IA diz que abriu sem abrir (SQUAD1-164) --------------------------------------------


@pytest.mark.parametrize(
    ("texto", "conhecidos", "esperado"),
    [
        ("Pronto, Ana! Já avisei o síndico. O seu chamado é o número 15.", set(), True),
        ("Pronto, abri o chamado!", set(), True),
        ("O chamado nº 77 foi registrado.", {14}, True),
        ("Prontinho, Ana! Chamado registrado. Acompanhe por aqui: http://x", set(), True),
        ("Pronto, o síndico foi avisado.", set(), True),
        ("Pronto, chamado 128 aberto: http://app.teste/minhas-ocorrencias", {128}, False),
        ("Seu chamado 14 está em andamento.", {14}, False),
        ("O vazamento fica no apartamento número 101, no 3º andar?", set(), False),
        ("Quer que eu avise o síndico do vazamento?", set(), False),
        ("O chamado será aberto quando você confirmar.", set(), False),
    ],
)
def test_afirma_abertura_sem_abrir(texto, conhecidos, esperado):
    assert bot_agente.afirma_abertura_sem_abrir(texto, conhecidos) is esperado


def test_depois_de_abrir_de_verdade_frase_sem_numero_passa():
    assert not bot_agente.afirma_abertura_sem_abrir(
        "Pronto, o síndico foi avisado.", {128}, abriu=True
    )
    assert bot_agente.afirma_abertura_sem_abrir("Seu chamado 15 foi aberto.", {128}, abriu=True)


def test_abertura_inventada_vira_confirmacao_do_rascunho(banco):
    """Teste com a Gemini (09/12): "O seu chamado é o número 15" sem abrir nada."""
    roteiro = Roteiro(
        ([PROPOR, CONFIRMAR], "Pronto! Já avisei o síndico. O seu chamado é o número 15."),
    )
    resposta = responder(roteiro, "água caindo do teto da garagem, perto da vaga 12")
    assert banco.chamados == []
    assert resposta.texto == (
        'Para confirmar: abro o chamado "Água caindo do teto da garagem", em garagem, '
        "perto da vaga 12? Responda sim para eu abrir."
    )
    # O histórico guarda o texto que saiu, não o falso.
    conversa = bot_agente._conversas[CELULAR]
    assert _textos(conversa.historico[-1:]) == [resposta.texto]


def test_confirmacao_fixa_passa_pelo_filtro_de_links(banco):
    """A descrição do rascunho vem da pessoa: link de fora não sai na confirmação fixa."""
    propor = (
        "propor_chamado",
        {**PROPOR[1], "descricao": "Vazamento, veja golpe.example.com/premio"},
    )
    roteiro = Roteiro(([propor], "Pronto, abri o chamado!"))
    resposta = responder(roteiro, "vazamento na garagem, vaga 12")
    assert resposta.texto.startswith("Para confirmar")
    assert "golpe" not in resposta.texto


def test_abertura_inventada_sem_rascunho_vira_aviso_de_falha(banco):
    roteiro = Roteiro(([], "Pronto, abri o chamado número 15!"))
    resposta = responder(roteiro, "tem um vazamento")
    assert resposta.texto == bot_agente.aviso_de_falha()


def test_sem_rascunho_frase_de_abertura_passa():
    """Revisão da PR #109 (10/12): sem rascunho, a frase pode falar de um chamado antigo."""
    assert not bot_agente.afirma_abertura_sem_abrir(
        "De nada! O síndico já foi avisado.", set(), rascunho_pendente=False
    )
    assert not bot_agente.afirma_abertura_sem_abrir(
        "Seu chamado foi aberto ontem e está em andamento.", set(), rascunho_pendente=False
    )
    # Número inventado continua barrado, com ou sem rascunho.
    assert bot_agente.afirma_abertura_sem_abrir(
        "Pronto, abri o chamado 999.", set(), rascunho_pendente=False
    )


def test_obrigado_depois_de_abrir_nao_vira_aviso_de_falha(banco):
    """Revisão da PR #109 (10/12): "Obrigado" → "O síndico já foi avisado." saía trocado."""
    roteiro = Roteiro(
        ([PROPOR], "Abro o chamado do vazamento na garagem?"),
        ([CONFIRMAR], "Pronto, chamado 128 aberto: http://app.teste/minhas-ocorrencias"),
        ([], "De nada! O síndico já foi avisado."),
        ([], "Seu chamado foi aberto ontem e está em andamento."),
    )
    enviar(responder(roteiro, "água caindo do teto da garagem, perto da vaga 12"))
    enviar(responder(roteiro, "pode", agora=1100.0))
    assert responder(roteiro, "obrigado", agora=1200.0).texto == (
        "De nada! O síndico já foi avisado."
    )
    assert responder(roteiro, "já resolveram?", agora=1300.0).texto == (
        "Seu chamado foi aberto ontem e está em andamento."
    )


def test_abertura_de_verdade_passa(banco):
    roteiro = Roteiro(
        ([PROPOR], "Abro o chamado do vazamento na garagem?"),
        ([CONFIRMAR], "Pronto, chamado 128 aberto: http://app.teste/minhas-ocorrencias"),
    )
    enviar(responder(roteiro, "água caindo do teto da garagem, perto da vaga 12"))
    segunda = responder(roteiro, "pode", agora=1100.0)
    assert segunda.texto.startswith("Pronto, chamado 128 aberto")


# --- Bloco que a pessoa não disse (SQUAD1-170) ----------------------------------------------


def _propor_elevador(local: str):
    return ("propor_chamado", {**PROPOR[1], "descricao": "Elevador parado", "local": local})


@pytest.mark.parametrize(
    ("local", "falas", "esperado"),
    [
        # Teste de 09/12: só "Segundo andar", e a IA pôs o bloco A do cadastro.
        ("2º andar do bloco A", ["Elevador parado", "Segundo andar"], {"a"}),
        ("2º andar do bloco A", ["Elevador parado no bloco A", "Segundo andar"], set()),
        ("2º andar do bloco B", ["Elevador parado", "B, segundo andar"], set()),
        ("Bloco B, 2º andar", ["Elevador parado", "no B"], set()),
        ("Torre 2, hall", ["Vazamento no hall", "torre 2"], set()),
        ("Bl. B, hall", ["Vazamento no hall da torre 1"], {"b"}),
        ("2º andar", ["Elevador parado", "Segundo andar"], set()),
        # Dentro da unidade dela, o bloco do cadastro vale.
        ("Apto 301, bloco A, banheiro", ["Vazamento no meu banheiro"], set()),
        ("Garagem do bloco A", ["Vazamento na garagem, a água vem do teto"], {"a"}),
    ],
)
def test_blocos_nao_ditos(local, falas, esperado):
    assert bot_agente.blocos_nao_ditos(local, falas, {"a"}) == esperado


def test_bloco_do_cadastro_em_area_comum_e_recusado(banco):
    roteiro = Roteiro(
        ([], "Em qual bloco e andar fica esse elevador?"),
        ([_propor_elevador("2º andar do bloco A")], "Em qual bloco fica esse elevador?"),
    )
    enviar(responder(roteiro, "Elevador parado"))
    segunda = responder(roteiro, "Segundo andar", agora=1100.0)
    conversa = bot_agente._conversas[CELULAR]
    assert conversa.proposta is None
    assert any("a pessoa não disse esse bloco" in r for r in roteiro.retornos)
    assert segunda.texto == "Em qual bloco fica esse elevador?"


def test_bloco_dito_pela_pessoa_passa(banco):
    roteiro = Roteiro(
        ([], "Em qual bloco e andar fica esse elevador?"),
        ([_propor_elevador("2º andar do bloco A")], "Abro o chamado do elevador do bloco A?"),
    )
    enviar(responder(roteiro, "Elevador parado"))
    responder(roteiro, "bloco A, segundo andar", agora=1100.0)
    proposta = bot_agente._conversas[CELULAR].proposta
    assert proposta is not None
    assert proposta.local == "2º andar do bloco A"


def test_instrucoes_dizem_que_o_bloco_do_cadastro_so_vale_na_unidade():
    texto = " ".join(bot_agente.instrucoes().split())
    assert "SÓ VALEM PARA PROBLEMA DENTRO DA UNIDADE DA PESSOA" in texto
    assert "nunca complete com o bloco dela" in texto
