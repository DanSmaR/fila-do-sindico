import { describe, expect, it } from 'vitest'
import {
  funcionarioSugeridoAtivo,
  mensagemDeErroAssumir,
  mensagemDeErroDelegacao,
  ordenarFuncionariosComSugestao,
  primeiroNome,
  responsaveisGestorPorOcorrencia,
  rotuloFuncao,
  sugestoesPorOcorrencia,
  type SugestaoDaOcorrencia,
  type SugestaoLinha,
} from './sugestaoFuncionario'

const FUNC_SEBASTIAO = {
  id: 'func-sebastiao',
  nome: 'Sebastião Moura',
  funcao: 'Zelador',
  celular: '5511900000101',
  ativo: true,
}

const FUNC_CLAUDIA_INATIVA = {
  id: 'func-claudia',
  nome: 'Cláudia Reis',
  funcao: 'Porteiro',
  celular: '5511900000102',
  ativo: false,
}

describe('sugestaoFuncionario (SQUAD1-120)', () => {
  it('extrai o primeiro nome e coloca a função em minúsculas', () => {
    expect(primeiroNome('Sebastião Moura')).toBe('Sebastião')
    expect(primeiroNome('  Ana   Clara  ')).toBe('Ana')
    expect(primeiroNome('Josué')).toBe('Josué')
    expect(rotuloFuncao(' Zelador ')).toBe('zelador')
  })

  it('mapeia sugestão ativa (cenário Sugestão pela função e pela carga)', () => {
    const linhas: SugestaoLinha[] = [
      {
        id: 'sug-1',
        ocorrencia_id: 'oco-lampada',
        funcionario_id: FUNC_SEBASTIAO.id,
        motivo: 'Zelador disponível no Edifício Jacarandá com menor carga.',
        created_at: '2026-12-03T01:00:00.123000+00:00',
        funcionarios: FUNC_SEBASTIAO,
      },
    ]

    const resultado = sugestoesPorOcorrencia(linhas)
    expect(resultado['oco-lampada']).toEqual({
      tipo: 'sugerido',
      sugestaoId: 'sug-1',
      motivo: 'Zelador disponível no Edifício Jacarandá com menor carga.',
      funcionario: {
        id: 'func-sebastiao',
        nome: 'Sebastião Moura',
        primeiroNome: 'Sebastião',
        funcao: 'Zelador',
        celular: '5511900000101',
      },
    })
  })

  it('mapeia quando ninguém serve (cenário Sem funcionário indicado)', () => {
    const linhas: SugestaoLinha[] = [
      {
        id: 'sug-elevador',
        ocorrencia_id: 'oco-elevador',
        funcionario_id: null,
        motivo: 'Nenhum funcionário do prédio cuida de elevador.',
        created_at: '2026-12-03T01:00:00Z',
        funcionarios: null,
      },
    ]

    expect(sugestoesPorOcorrencia(linhas)['oco-elevador']).toEqual({
      tipo: 'sem_sugestao',
      sugestaoId: 'sug-elevador',
      motivo: 'Nenhum funcionário do prédio cuida de elevador.',
      funcionarioDesativado: false,
    })
  })

  it('usa apenas a sugestão mais recente, desempatando por microssegundos e id', () => {
    const linhas: SugestaoLinha[] = [
      {
        id: 'sug-a',
        ocorrencia_id: 'oco-1',
        funcionario_id: FUNC_SEBASTIAO.id,
        motivo: 'Mais antiga',
        created_at: '2026-12-03T01:00:00.100001+00:00',
        funcionarios: FUNC_SEBASTIAO,
      },
      {
        id: 'sug-b',
        ocorrencia_id: 'oco-1',
        funcionario_id: null,
        motivo: 'Mais recente no mesmo milissegundo (microssegundos maiores)',
        created_at: '2026-12-03T01:00:00.100009+00:00',
        funcionarios: null,
      },
      {
        id: 'sug-1',
        ocorrencia_id: 'oco-2',
        funcionario_id: null,
        motivo: 'Mesmo instante, id menor',
        created_at: '2026-12-03T01:00:00.500000+00:00',
        funcionarios: null,
      },
      {
        id: 'sug-2',
        ocorrencia_id: 'oco-2',
        funcionario_id: FUNC_SEBASTIAO.id,
        motivo: 'Mesmo instante, id maior',
        created_at: '2026-12-03T01:00:00.500000+00:00',
        funcionarios: FUNC_SEBASTIAO,
      },
      {
        id: 'a0000000-0000-0000-0000-000000000001',
        ocorrencia_id: 'oco-fuso',
        funcionario_id: null,
        motivo: 'Mesmo microssegundo em UTC, id menor',
        created_at: '2026-12-03T04:00:00.250000+00:00',
        funcionarios: null,
      },
      {
        id: 'b0000000-0000-0000-0000-000000000002',
        ocorrencia_id: 'oco-fuso',
        funcionario_id: FUNC_SEBASTIAO.id,
        motivo: 'Mesmo microssegundo em BRT (-03:00), id maior em ASCII',
        created_at: '2026-12-03T01:00:00.250000-03:00',
        funcionarios: FUNC_SEBASTIAO,
      },
    ]

    const mapa = sugestoesPorOcorrencia(linhas)
    expect(mapa['oco-1']).toMatchObject({
      tipo: 'sem_sugestao',
      sugestaoId: 'sug-b',
      funcionarioDesativado: false,
    })
    expect(mapa['oco-2']).toMatchObject({
      tipo: 'sugerido',
      sugestaoId: 'sug-2',
    })
    expect(mapa['oco-fuso']).toMatchObject({
      tipo: 'sugerido',
      sugestaoId: 'b0000000-0000-0000-0000-000000000002',
    })
  })

  it('marca sem_sugestao quando o funcionário sugerido foi desativado, sem voltar para sugestão antiga', () => {
    const linhas: SugestaoLinha[] = [
      {
        id: 'sug-antiga',
        ocorrencia_id: 'oco-3',
        funcionario_id: FUNC_SEBASTIAO.id,
        motivo: 'Sugestão anterior válida',
        created_at: '2026-12-03T01:00:00Z',
        funcionarios: FUNC_SEBASTIAO,
      },
      {
        id: 'sug-recente',
        ocorrencia_id: 'oco-3',
        funcionario_id: FUNC_CLAUDIA_INATIVA.id,
        motivo: 'Sugestão mais recente para funcionária agora desativada',
        created_at: '2026-12-03T01:05:00Z',
        funcionarios: FUNC_CLAUDIA_INATIVA,
      },
    ]

    expect(sugestoesPorOcorrencia(linhas)['oco-3']).toEqual({
      tipo: 'sem_sugestao',
      sugestaoId: 'sug-recente',
      motivo: 'Sugestão mais recente para funcionária agora desativada',
      funcionarioDesativado: true,
    })
  })

  it('traduz erros esperados de delegar_ocorrencia e oculta erros técnicos', () => {
    expect(
      mensagemDeErroDelegacao({
        code: '22023',
        message: 'Este funcionário não está mais ativo neste condomínio.',
      }),
    ).toBe('Este funcionário não está mais ativo neste condomínio.')

    expect(
      mensagemDeErroDelegacao({
        code: '42501',
        message: 'Apenas o gestor do condomínio pode delegar esta ocorrência.',
      }),
    ).toBe('Apenas o gestor do condomínio pode delegar esta ocorrência.')

    expect(
      mensagemDeErroDelegacao({
        code: '42501',
        message: 'permission denied for table funcionarios',
      }),
    ).toBe('Não foi possível delegar a ocorrência. Tente de novo.')

    expect(
      mensagemDeErroDelegacao({
        code: 'XX000',
        message: 'internal error',
      }),
    ).toBe('Não foi possível delegar a ocorrência. Tente de novo.')
  })

  it('identifica o sugerido ativo na lista e coloca no topo sem alterar a ordem dos demais (SQUAD1-121)', () => {
    const lista = [
      { id: 'func-claudia', nome: 'Cláudia Reis' },
      { id: 'func-josue', nome: 'Josué Almeida' },
      { id: 'func-sebastiao', nome: 'Sebastião Moura' },
    ]
    const sugestaoSebastiao: SugestaoDaOcorrencia = {
      tipo: 'sugerido',
      sugestaoId: 'sug-1',
      motivo: 'Zelador do prédio com menor carga.',
      funcionario: {
        id: 'func-sebastiao',
        nome: 'Sebastião Moura',
        primeiroNome: 'Sebastião',
        funcao: 'Zelador',
        celular: '5511900000101',
      },
    }
    const sugestaoDesativado: SugestaoDaOcorrencia = {
      tipo: 'sugerido',
      sugestaoId: 'sug-2',
      motivo: 'Antigo',
      funcionario: {
        id: 'func-removido',
        nome: 'Pedro',
        primeiroNome: 'Pedro',
        funcao: 'Zelador',
        celular: '5511900000199',
      },
    }
    const semSugestao: SugestaoDaOcorrencia = {
      tipo: 'sem_sugestao',
      sugestaoId: 'sug-3',
      motivo: 'Ninguém cuida de elevador.',
      funcionarioDesativado: false,
    }

    expect(funcionarioSugeridoAtivo(lista, sugestaoSebastiao)).toBe('func-sebastiao')
    expect(funcionarioSugeridoAtivo(lista, sugestaoDesativado)).toBeNull()
    expect(funcionarioSugeridoAtivo(lista, semSugestao)).toBeNull()
    expect(funcionarioSugeridoAtivo(lista, undefined)).toBeNull()

    const ordenada = ordenarFuncionariosComSugestao(lista, sugestaoSebastiao)
    expect(ordenada.map((f) => f.id)).toEqual(['func-sebastiao', 'func-claudia', 'func-josue'])
    // Não muta o array original.
    expect(lista.map((f) => f.id)).toEqual(['func-claudia', 'func-josue', 'func-sebastiao'])
    expect(ordenarFuncionariosComSugestao(lista, semSugestao)).toBe(lista)
  })

  it('mapeia responsáveis gestores ("Eu cuido") e traduz erros de assumir_ocorrencia', () => {
    expect(
      responsaveisGestorPorOcorrencia([
        { ocorrencia_id: 'oco-1', gestor_id: 'gestor-1', profiles: { nome: 'Helena Prado' } },
        { ocorrencia_id: 'oco-2', gestor_id: 'gestor-2', profiles: null },
      ]),
    ).toEqual({
      'oco-1': { gestorId: 'gestor-1', nome: 'Helena Prado' },
      'oco-2': { gestorId: 'gestor-2', nome: 'Gestor' },
    })

    expect(
      mensagemDeErroAssumir({
        code: '22023',
        message: 'Não é possível assumir uma ocorrência concluída.',
      }),
    ).toBe('Não é possível assumir uma ocorrência concluída.')

    expect(
      mensagemDeErroAssumir({
        code: '42501',
        message: 'Apenas o gestor do condomínio pode assumir esta ocorrência.',
      }),
    ).toBe('Apenas o gestor do condomínio pode assumir esta ocorrência.')

    expect(
      mensagemDeErroAssumir({
        code: '42501',
        message: 'permission denied for function assumir_ocorrencia',
      }),
    ).toBe('Não foi possível assumir a ocorrência. Tente de novo.')
  })
})
