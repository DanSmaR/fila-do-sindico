import { describe, expect, it } from 'vitest'
import { formatarCnpj, limparCnpj } from './cnpj'

describe('limparCnpj', () => {
  it('tira a pontuação e passa as letras para maiúscula', () => {
    expect(limparCnpj('12.abc.345/01de-35')).toBe('12ABC34501DE35')
  })

  it('só deixa número nos 2 últimos caracteres', () => {
    expect(limparCnpj('12ABC34501DEX5')).toBe('12ABC34501DE5')
  })

  it('para em 14 caracteres', () => {
    expect(limparCnpj('112223330001819')).toBe('11222333000181')
  })
})

describe('formatarCnpj', () => {
  it('formata com letras e números', () => {
    expect(formatarCnpj('12abc34501de35')).toBe('12.ABC.345/01DE-35')
  })

  it('formata o CNPJ só de números como antes', () => {
    expect(formatarCnpj('11222333000181')).toBe('11.222.333/0001-81')
  })
})
