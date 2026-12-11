// Ajuda visual com o CNPJ. A validação de verdade fica em validacao.ts e no banco.
// Desde julho de 2026 a Receita emite CNPJ com letras e números (SQUAD1-172): os 12 primeiros
// caracteres podem ser letras maiúsculas ou números, e os 2 últimos são sempre números.

export const CNPJ_CARACTERES = 14

export function somenteDigitos(valor: string) {
  return valor.replace(/\D/g, '')
}

// Tira pontuação e espaço, passa para maiúscula e só deixa número nos 2 últimos.
export function limparCnpj(valor: string) {
  const caracteres = valor.toUpperCase().replace(/[^0-9A-Z]/g, '')
  const base = caracteres.slice(0, 12)
  const finais = caracteres.slice(12).replace(/\D/g, '').slice(0, 2)
  return base + finais
}

// Máscara 00.000.000/0000-00. Aceita valor parcial (enquanto o usuário digita).
export function formatarCnpj(valor: string) {
  const d = limparCnpj(valor)
  if (d.length <= 2) return d
  if (d.length <= 5) return `${d.slice(0, 2)}.${d.slice(2)}`
  if (d.length <= 8) return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5)}`
  if (d.length <= 12) return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8)}`
  return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}-${d.slice(12)}`
}
