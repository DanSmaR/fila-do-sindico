import { describe, expect, it } from 'vitest'
import { cnpjValido, normalizarEspacos, validarNomePessoa } from './validacao'

describe('normalizarEspacos', () => {
  it('tira as pontas e junta os espaços repetidos', () => {
    expect(normalizarEspacos('  Ana   Maria  ')).toBe('Ana Maria')
  })

  it('só espaços vira vazio', () => {
    expect(normalizarEspacos('    ')).toBe('')
  })
})

describe('validarNomePessoa', () => {
  it('aceita nomes com acento, apóstrofo e hífen', () => {
    expect(validarNomePessoa('João da Silva')).toBeNull()
    expect(validarNomePessoa("Maria D'Ávila")).toBeNull()
    expect(validarNomePessoa('Ana-Clara Gonçalves')).toBeNull()
  })

  it('recusa vazio, curto e longo', () => {
    expect(validarNomePessoa('')).toBe('Informe o nome.')
    expect(validarNomePessoa('A')).toMatch('pelo menos 2')
    expect(validarNomePessoa('a'.repeat(101))).toMatch('no máximo 100')
  })

  it('recusa números e símbolos', () => {
    expect(validarNomePessoa('Ana 2')).toMatch('só pode ter letras')
    expect(validarNomePessoa('@@@')).toMatch('só pode ter letras')
    expect(validarNomePessoa('Ana.')).toMatch('só pode ter letras')
    expect(validarNomePessoa("Ana -- Maria")).toMatch('só pode ter letras')
  })
})

describe('cnpjValido', () => {
  it('aceita CNPJ com os dígitos certos', () => {
    expect(cnpjValido('11222333000181')).toBe(true)
    expect(cnpjValido('11444777000161')).toBe(true)
  })

  it('aceita CNPJ com letras e números (exemplo da Receita)', () => {
    expect(cnpjValido('12ABC34501DE35')).toBe(true)
    expect(cnpjValido('12ABC34501DE36')).toBe(false)
    expect(cnpjValido('12ABC34501DEA5')).toBe(false)
    expect(cnpjValido('12abc34501de35')).toBe(false)
  })

  it('recusa dígito errado e números repetidos', () => {
    expect(cnpjValido('11222333000182')).toBe(false)
    expect(cnpjValido('00000000000000')).toBe(false)
    expect(cnpjValido('11111111111111')).toBe(false)
  })

  it('recusa tamanho errado', () => {
    expect(cnpjValido('1122233300018')).toBe(false)
  })
})
