// Regras dos campos de texto dos formulários (SQUAD1-172). As mesmas regras estão no banco
// (migração da SQUAD1-172): aqui é só para avisar na hora, com a nossa mensagem.

export const LIMITE_NOME_PESSOA = 100
export const LIMITE_UNIDADE = 20
export const LIMITE_NOME_CONDOMINIO = 120
export const LIMITE_LOCAL = 200
export const LIMITE_MOTIVO = 800
export const LIMITE_EMAIL = 254
// O Supabase recusa senha com mais de 72 caracteres.
export const LIMITE_SENHA = 72

// Tira os espaços das pontas e junta os repetidos ("  Ana   Maria " vira "Ana Maria").
export function normalizarEspacos(texto: string) {
  return texto.trim().replace(/\s+/g, ' ')
}

// Letras (com acento), separadas por um espaço, apóstrofo ou hífen: "Maria D'Ávila", "Ana-Clara".
const NOME_DE_PESSOA = /^\p{L}+(?:[ '’-]\p{L}+)*$/u

// Devolve a mensagem de erro, ou null se o nome serve. Recebe o nome já normalizado.
export function validarNomePessoa(nome: string) {
  if (!nome) return 'Informe o nome.'
  if (nome.length < 2) return 'O nome precisa ter pelo menos 2 letras.'
  if (nome.length > LIMITE_NOME_PESSOA) {
    return `O nome pode ter no máximo ${LIMITE_NOME_PESSOA} caracteres.`
  }
  if (!NOME_DE_PESSOA.test(nome)) {
    return 'O nome só pode ter letras, espaço, apóstrofo e hífen.'
  }
  return null
}

// Dígitos verificadores do CNPJ, com letras e números (regra da Receita desde julho de 2026).
// Recebe os 14 caracteres já limpos (limparCnpj). Cada caractere vale o código ASCII menos 48:
// '0' a '9' valem 0 a 9 e 'A' vale 17, como no cálculo da Receita.
export function cnpjValido(cnpj: string) {
  if (!/^[0-9A-Z]{12}\d{2}$/.test(cnpj) || /^(.)\1{13}$/.test(cnpj)) return false
  const digito = (base: string) => {
    const pesos = base.length === 12 ? [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2] : [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    const soma = pesos.reduce((total, peso, i) => total + peso * (base.charCodeAt(i) - 48), 0)
    const resto = soma % 11
    return resto < 2 ? 0 : 11 - resto
  }
  const primeiro = digito(cnpj.slice(0, 12))
  const segundo = digito(cnpj.slice(0, 12) + primeiro)
  return cnpj.endsWith(`${primeiro}${segundo}`)
}
