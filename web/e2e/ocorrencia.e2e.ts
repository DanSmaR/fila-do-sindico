import { expect, test, type Page } from '@playwright/test'

const senha = 'senha123'

async function entrar(page: Page, email: string) {
  await page.goto('/login')
  await page.getByLabel(/E-mail/i).fill(email)
  await page.getByLabel(/Senha/i).fill(senha)
  await page.getByRole('button', { name: 'Entrar' }).click()
}

test('atualiza a contagem de relatos ao retirar um deles do grupo', async ({ page: gestor, browser }) => {
  const morador = await browser.newPage({ baseURL: 'http://127.0.0.1:5173' })
  const identificador = `Relato CI ${Date.now()}`
  const descricoes = [1, 2, 3].map((numero) => `${identificador} - Lâmpada apagada ${numero}.`)
  const cartoes = gestor.getByRole('listitem').filter({ hasText: identificador })

  try {
    await entrar(morador, 'morador.ana@teste.local')
    for (const descricao of descricoes) {
      await morador.getByLabel(/Onde fica/).fill('Garagem')
      await morador.getByPlaceholder('Descreva o que aconteceu').fill(descricao)
      await morador.getByRole('button', { name: 'Enviar ocorrência' }).click()
      await expect(morador.getByPlaceholder('Descreva o que aconteceu')).toHaveValue('')
      await expect(morador.getByText(descricao, { exact: true })).toBeVisible()
    }

    await entrar(gestor, 'gestor.aurora@teste.local')
    await gestor.getByRole('button', { name: 'Selecionar para agrupar' }).click()
    for (const descricao of descricoes) {
      await cartoes.filter({ hasText: descricao }).getByRole('checkbox').check()
    }
    await gestor.getByRole('button', { name: 'Agrupar ocorrências', exact: true }).click()
    await expect(cartoes).toHaveCount(1)
    await expect(cartoes.getByText('3 relatos', { exact: true })).toBeVisible()
    await cartoes.getByRole('link').click()

    const janela = gestor.getByRole('dialog')
    const relato = janela.getByRole('listitem').filter({
      has: gestor.getByRole('button', { name: 'Tirar do grupo' }),
    }).first()
    const descricaoRetirada = await relato.getByText(identificador, { exact: false }).innerText()
    await relato.getByRole('button', { name: 'Tirar do grupo' }).click()
    await expect(janela.getByText('Relato retirado do grupo.')).toBeVisible()
    await janela.getByRole('button', { name: 'Fechar ocorrência' }).click()

    await expect(cartoes.filter({ hasText: descricaoRetirada })).toBeVisible()
    await expect(cartoes.getByText('2 relatos', { exact: true })).toBeVisible()

    await gestor.reload()
    await expect(cartoes.filter({ hasText: descricaoRetirada })).toBeVisible()
    await expect(cartoes.getByText('2 relatos', { exact: true })).toBeVisible()
  } finally {
    await morador.close()
  }
})

test('morador cadastra ocorrência e acompanha o status atualizado pelo gestor', async ({
  page: cadastro,
  browser,
}) => {
  const sufixo = Date.now().toString()
  // O nome só aceita letras (SQUAD1-172): o sufixo vira letras (0 → a, 1 → b...).
  const nome = `Morador CI ${sufixo.replace(/\d/g, (d) => String.fromCharCode(97 + Number(d)))}`
  const email = `morador.${sufixo}@teste.local`
  const local = `Garagem CI ${sufixo}`
  const gestor = await browser.newPage({ baseURL: 'http://127.0.0.1:5173' })
  const morador = await browser.newPage({ baseURL: 'http://127.0.0.1:5173' })

  try {
    await cadastro.goto('/cadastro')
    await cadastro.getByRole('combobox', { name: /Condomínio/ })
      .selectOption({ label: 'Condomínio Aurora' })
    await cadastro.getByLabel(/^Nome/).fill(nome)
    await cadastro.getByLabel(/^Unidade/).fill('Bloco A, apto 101')
    await cadastro.getByLabel(/Celular/).fill(`119${sufixo.slice(-8)}`)
    await cadastro.getByLabel(/E-mail/).fill(email)
    await cadastro.getByLabel(/^Senha/).fill(senha)
    await cadastro.getByLabel(/Confirmar senha/).fill(senha)
    await cadastro.getByRole('button', { name: 'Enviar cadastro' }).click()
    await expect(cadastro).toHaveURL(/\/sem-acesso$/)

    await entrar(gestor, 'gestor.aurora@teste.local')
    const aprovar = gestor.getByRole('button', { name: `Aprovar ${nome}` })
    await aprovar.click()
    await expect(aprovar).toHaveCount(0)

    await entrar(morador, email)
    await expect(morador).toHaveURL(/\/minhas-ocorrencias$/)
    await morador.getByLabel(/Onde fica/).fill(local)
    await morador.getByPlaceholder('Descreva o que aconteceu')
      .fill('A lâmpada da garagem está apagada.')
    await morador.getByRole('button', { name: 'Enviar ocorrência' }).click()
    await expect(morador.getByText(/Ocorrência enviada/)).toBeVisible()

    await gestor.reload()
    const cartao = gestor.getByRole('listitem').filter({ hasText: local })
    await cartao.getByRole('link').click()
    const janela = gestor.getByRole('dialog')
    await janela.getByRole('combobox', { name: 'Mudar status' }).selectOption('em_andamento')
    await expect(janela.getByRole('definition').filter({ hasText: /^Em andamento$/ })).toBeVisible()
    await janela.getByRole('button', { name: 'Fechar ocorrência' }).click()
    await expect(gestor.getByRole('region', { name: 'Em andamento' })
      .getByText(local, { exact: false })).toBeVisible()

    await morador.reload()
    await expect(morador.getByRole('listitem').filter({ hasText: local })
      .getByText('Em análise', { exact: true })).toBeVisible()
  } finally {
    await morador.close()
    await gestor.close()
  }
})
