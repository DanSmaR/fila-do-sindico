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

    def identificar_morador(self, celular: str, **_) -> ferramentas.IdentificacaoMorador:
        if self.falha_ao_identificar:
            raise RuntimeError("banco fora do ar")
        return identificacao(self.situacao)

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
    yield
    bot_agente.esquecer_conversas()


class Roteiro:
    """Modelo de teste: em cada resposta, chama as ferramentas do roteiro e depois escreve."""

    def __init__(self, *turnos: tuple[list[tuple[str, dict]], str]) -> None:
        self.turnos = list(turnos)
        self.vistos: list[list[ModelMessage]] = []
        self.retornos: list[str] = []
        self.instrucoes: list[str | None] = []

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
        ([PROPOR, CONFIRMAR], "Quer que eu avise o síndico do vazamento na garagem?"),
        ([CONFIRMAR], "Pronto, chamado 128 aberto: http://app.teste/minhas-ocorrencias"),
    )

    primeira = responder(roteiro, "tá caindo água do teto da garagem", "perto da vaga 12")
    enviar(primeira)
    assert banco.chamados == []
    assert any("ainda não viu o resumo" in r for r in roteiro.retornos)

    segunda = responder(roteiro, "pode sim, obrigada")
    enviar(segunda)
    assert len(banco.chamados) == 1
    chamado = banco.chamados[0]
    assert chamado["local"] == "garagem, perto da vaga 12"
    assert chamado["condominio_id"] == CONDOMINIO
    assert chamado["imovel_id"] == IMOVEL
    assert chamado["conversa_id"] == banco.conversa_id
    assert any("Número 128" in r and "minhas-ocorrencias" in r for r in roteiro.retornos)


def test_confirmar_sem_rascunho_nao_abre(banco):
    roteiro = Roteiro(([CONFIRMAR], "Me conta o que aconteceu?"))
    enviar(responder(roteiro, "pode abrir"))
    assert banco.chamados == []
    assert any("não há rascunho" in r for r in roteiro.retornos)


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


def responder_sem_ia(*mensagens: str):
    return asyncio.run(
        bot_agente.responder(CELULAR, list(mensagens), modelo=FunctionModel(_sem_ia))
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
