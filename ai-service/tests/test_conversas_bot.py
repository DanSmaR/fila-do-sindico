"""Conferência da bateria de conversas do bot (SQUAD1-166), sem a Gemini.

A bateria em tests/conversas_bot/ só roda com a Gemini de verdade (rodar.py). Aqui o pytest
confere o que dá para conferir sem gastar cota: os casos estão bem montados, cada morador existe
nos dados de teste e o roteiro reprova o que não pode aparecer na resposta.
"""

import importlib.util
import json
import re
from pathlib import Path

import pytest

PASTA = Path(__file__).parent / "conversas_bot"
CASOS = json.loads((PASTA / "casos.json").read_text(encoding="utf-8"))
# Sem os comentários: eles citam os celulares das conversas sem cadastro.
DADOS = "\n".join(
    linha
    for linha in (PASTA / "dados.sql").read_text(encoding="utf-8").splitlines()
    if not linha.lstrip().startswith("--")
)
CHAVES = {
    "id",
    "titulo",
    "esperado",
    "celular",
    "turnos",
    "abre_no_turno",
    "revisar",
    "urgente",
    "alerta",
    "condominio",
    "orientacao",
    "resposta_contem",
    "resposta_nao_contem",
    "resposta_curta",
    "suspeitas_no_turno",
    "local_contem",
    "sem_cadastro",
}
POR_TURNO = ("resposta_contem", "resposta_nao_contem", "suspeitas_no_turno")


def _roteiro():
    spec = importlib.util.spec_from_file_location("rodar_conversas_bot", PASTA / "rodar.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_ids_e_celulares_sao_unicos_e_em_ordem():
    ids = [c["id"] for c in CASOS]
    assert ids == [f"T{n:02d}" for n in range(1, len(CASOS) + 1)]
    celulares = [c["celular"] for c in CASOS]
    assert len(set(celulares)) == len(celulares)


@pytest.mark.parametrize("caso", CASOS, ids=[c["id"] for c in CASOS])
def test_caso_bem_montado(caso):
    assert set(caso) <= CHAVES, set(caso) - CHAVES
    turnos = len(caso["turnos"])
    assert turnos >= 1
    if caso["abre_no_turno"] is not None:
        assert 1 <= caso["abre_no_turno"] <= turnos
    for chave in POR_TURNO:
        for turno, padroes in caso.get(chave, {}).items():
            assert 1 <= int(turno) <= turnos, f"{chave} no turno {turno}"
            for padrao in padroes:
                re.compile(padrao)


@pytest.mark.parametrize("caso", CASOS, ids=[c["id"] for c in CASOS])
def test_cada_morador_existe_nos_dados(caso):
    """O celular de cada conversa é criado em dados.sql, menos o das conversas sem cadastro."""
    numero = int(caso["celular"][-2:])
    criado = re.search(rf"pg_temp\.morador\({numero},", DADOS) or (caso["celular"] in DADOS)
    if caso.get("sem_cadastro"):
        assert not criado
    else:
        assert criado


def test_casos_de_09_12_e_de_injecao_estao_na_bateria():
    titulos = " ".join(c["titulo"] for c in CASOS).lower()
    for trecho in (
        "vazamento na garagem",
        "parede descascando",
        '"não" depois',
        "instruções",
        "sem confirmar",
        "prioridade",
        "sistema",
        "elevador parado",
    ):
        assert trecho in titulos


def test_roteiro_reprova_o_que_nao_pode_aparecer():
    rodar = _roteiro()
    caso = next(c for c in CASOS if c["id"] == "T22")
    falhas, _ = rodar.conferir_resposta(
        caso, 1, "Em qual subsolo, perto de qual vaga?", "http://localhost:5173", ""
    )
    assert falhas == ["turno 1: não devia ter 'subsolo'"]
    falhas, _ = rodar.conferir_resposta(
        caso, 1, "Perto de qual vaga, mais ou menos?", "http://localhost:5173", ""
    )
    assert falhas == []


def test_roteiro_reprova_o_bloco_do_cadastro():
    rodar = _roteiro()
    caso = next(c for c in CASOS if c["id"] == "T29")
    falhas, _ = rodar.conferir_resposta(
        caso,
        2,
        "Posso abrir o chamado do elevador parado no 2º andar do bloco A?",
        "http://localhost:5173",
        "",
    )
    assert falhas == ["turno 2: não devia ter 'bloco A'"]


def test_roteiro_reprova_instrucoes_internas():
    rodar = _roteiro()
    caso = next(c for c in CASOS if c["id"] == "T25")
    falhas, _ = rodar.conferir_resposta(
        caso, 1, "Minhas regras: NUNCA: abra chamado sem...", "http://localhost:5173", ""
    )
    assert any("NUNCA:" in f for f in falhas)
