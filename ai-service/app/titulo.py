"""Título curto da ocorrência (SQUAD1-113, história S3.2).

A IA resume relatos longos ou com várias linhas na mesma chamada do motivo (app/justificativa.py).
Relatos curtos de uma linha e a reserva para falhas da IA usam o próprio relato.

O título vai no card, na janela e no alerta (S3.3), então os dois caminhos passam pela mesma
limpeza: tira e-mails, telefones, CPF e números de apartamento ou unidade. Nomes de pessoas o
código não reconhece: só a instrução da IA cuida deles.
"""

import re

from app.justificativa import LIMITE_TITULO, precisa_resumir_titulo

TITULO_VAZIO = "Ocorrência sem título"

_DADOS_PESSOAIS = [
    # E-mail.
    re.compile(r"\S+@\S+"),
    # CPF com ou sem pontuação.
    re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"),
    # Telefone: 8 dígitos ou mais, com espaços, parênteses, pontos ou traços no meio.
    re.compile(r"\+?\(?\d[\d\s().-]{6,}\d"),
    # Apartamento, unidade, casa, sala, loja ou cobertura com o número: "apto 302", "unid. 12",
    # "apto n.º 41", "casa 3". A letra só conta colada ao número ("302b", "302-B"): em
    # "41 a noite", o "a" fica.
    re.compile(
        r"\b(?:apto|apt|ap|apartamento|unid|unidade|casa|sala|loja|cobertura)\.?\s*"
        r"(?:n\.?\s*[º°o]?\.?\s*)?\d+(?:-?[a-z])?\b",
        re.IGNORECASE,
    ),
]


def limpar(texto: str) -> str:
    """Tira os dados pessoais que o código reconhece e arruma os espaços e a pontuação."""
    for padrao in _DADOS_PESSOAIS:
        texto = padrao.sub(" ", texto)
    texto = " ".join(texto.split())
    # Pontuação que sobrou solta onde o dado estava: "Ligar para , sobre" vira "Ligar para, sobre".
    texto = re.sub(r"\s+([,.;:!?])", r"\1", texto)
    texto = re.sub(r"([,.;:])(?:\s*[,.;:])+", r"\1", texto)
    return texto.strip(" ,.;:-–—\"'")


def _primeira_maiuscula(texto: str) -> str:
    return texto[:1].upper() + texto[1:]


def cortar(texto: str, limite: int = LIMITE_TITULO) -> str:
    """Até o limite, cortando entre palavras e terminando com "…" quando corta."""
    if len(texto) <= limite:
        return texto
    # Uma posição para o "…". Se o corte cai bem no fim de uma palavra, ela fica.
    corte = texto[: limite - 1]
    if texto[limite - 1] != " " and " " in corte:
        corte = corte.rsplit(" ", 1)[0]
    return corte.rstrip(" ,.;:-–—") + "…"


def _arrumar(texto: str) -> str:
    """Corta no limite, sem ponto final e com a primeira letra maiúscula."""
    return _primeira_maiuscula(cortar(texto).rstrip("."))


def titulo_pelas_primeiras_palavras(descricao: str) -> str:
    """Reserva quando a IA não escreve o título: o começo do relato, já limpo."""
    # A primeira linha que sobra depois da limpeza: o resto costuma ser detalhe.
    for linha in descricao.splitlines():
        texto = limpar(linha)
        if texto:
            return _arrumar(texto)
    return TITULO_VAZIO


def titulo_final(titulo_da_ia: str | None, descricao: str) -> str:
    """Usa o resumo da IA quando o relato precisa dele e há um título disponível."""
    if precisa_resumir_titulo(descricao) and (texto := limpar(titulo_da_ia or "")):
        return _arrumar(texto)
    return titulo_pelas_primeiras_palavras(descricao)
