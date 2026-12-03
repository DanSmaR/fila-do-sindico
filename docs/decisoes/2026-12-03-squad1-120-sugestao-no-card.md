# Sugestão de funcionário e botão Enviar no card (SQUAD1-120)

Data: 03/12/2026

## Interface e fluxo no quadro

| Decisão | Motivo |
| --- | --- |
| A faixa de sugestão aparece só em ocorrências em Novo que já têm linha em `sugestoes_funcionario`; antes disso não mostra nada, e se a sugestão mais recente apontar funcionário nulo ou desativado mostra `"Sem sugestão de funcionário"` sem voltar para sugestões antigas | Segue as regras da [Sugestão de funcionário (SQUAD1-110)](2026-12-01-squad1-110-sugestao-de-funcionario.md) e evita mostrar estado enganoso antes da IA responder |
| O botão `Enviar` no card chama `delegar_ocorrencia` e abre a janela `"Ocorrência delegada"` com `"Abrir WhatsApp"` | Reaproveita o fluxo de `DelegarOcorrencia`, garante a criação do link por um clique do síndico sem bloqueio de pop-up e delega ao sugerido |
| O clique em `Enviar` e em `Delegar` chama `stopPropagation()` | Garante que a ação rápida no card nunca abra a janela da ocorrência (mesmo após a entrada da `SQUAD1-114`) |
