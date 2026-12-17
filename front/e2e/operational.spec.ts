import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

async function account(page: Page, request: APIRequestContext, label: string) {
  const slug = 'operacao-' + label + '-' + Date.now()
  const email = slug + '@example.com'
  const password = 'operacao-password-123'
  const created = await request.post('/api/companies', { data: {
    company: { name: 'Loja de camisetas', slug },
    admin: { name: 'Carla', username: 'carla', email, password },
  } })
  expect(created.status()).toBe(201)
  await page.goto('/login', { waitUntil: 'domcontentloaded' })
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Senha', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Entrar na minha conta' }).click()
  await expect(page.getByRole('button', { name: 'Sair da conta' })).toBeVisible()
  const mobileMenu = page.getByRole('button', { name: 'Abrir menu' })
  if (await mobileMenu.isVisible()) await mobileMenu.click()
  await page.getByRole('link', { name: 'Área operacional' }).click()
  await expect(page.getByRole('heading', { name: 'O que vamos fazer hoje?' })).toBeVisible()
  const token = await page.evaluate(() => JSON.parse(sessionStorage.getItem('leafa.session')!).access_token as string)
  return { Authorization: 'Bearer ' + token }
}

test('agrupa consumo equivalente, aplica despesas e alterna o modo de simulação', async ({ page, request, context }, testInfo) => {
  test.setTimeout(75_000)
  const headers = await account(page, request, testInfo.project.name)
  async function create(path: string, data: object) {
    const response = await request.post('/api' + path, { headers, data })
    expect(response.status(), await response.text()).toBe(201)
    return response.json()
  }
  const material = await create('/materials', {
    name: 'Malha', purchase_unit_code: 'kg', purchase_quantity: '1', purchase_cost: '70',
  })
  const rule = await create('/pricing-rules', {
    name: 'Acréscimo de venda', strategy_key: 'markup_percent', parameters: { percentage: '100' },
  })
  for (const [name, unit_code, quantity] of [['Camiseta clara', 'g', '125'], ['Camiseta escura', 'kg', '0.125']]) {
    await create('/operational/products', { name, pricing_rule_id: rule.id, materials: [{ material_id: material.id, unit_code, quantity }], production_stages: [] })
  }
  await page.goto('/operacao/configuracoes?aba=taxas')
  await page.getByLabel('Comissão (%)', { exact: true }).fill('10')
  await page.getByLabel('Tarifa fixa (R$)', { exact: true }).fill('1')
  await page.getByRole('button', { name: 'Adicionar despesa' }).click()
  await page.getByLabel('Nome da despesa').fill('Live')
  await page.getByLabel('Percentual sobre preço com desconto (%)').fill('5')
  await page.getByRole('button', { name: 'Salvar taxas' }).click()
  await expect(page.getByRole('status').getByText('Alterações salvas.')).toBeVisible()

  await page.getByRole('button', { name: 'Aparência', exact: true }).click()
  await page.getByRole('radio', { name: 'Escuro', exact: true }).check()
  await expect(page.locator('.op')).toHaveAttribute('data-theme', 'dark')
  await page.getByRole('button', { name: 'Desempenho', exact: true }).click()
  await page.getByRole('checkbox', { name: 'Modo econômico' }).check()
  await page.getByRole('link', { name: 'Precificação', exact: true }).click()
  const group = page.locator('.op-group')
  await expect(group).toHaveCount(1)
  await expect(group.getByText('2 produtos vinculados')).toBeVisible()
  await expect(group.getByText('R$ 8,75')).toBeVisible()
  await page.getByLabel('Desconto global').fill('90')
  await page.locator('.op-expense-disclosure summary').click()
  await page.getByRole('checkbox', { name: /Live/ }).check()
  await expect(group.getByText('Ganho com 25%')).toBeVisible()
  await page.getByRole('button', { name: 'Aplicar', exact: true }).click()
  await expect(group.getByText('Ganho com 90%')).toBeVisible()
  await expect(group.getByText(/Prejuízo/)).toBeVisible()
  await group.getByRole('button', { name: /Camiseta/ }).click()
  await expect(group.getByRole('heading', { name: 'Resultado por desconto' })).toBeVisible()
  await expect(group.getByRole('row', { name: /90%.*Aplicado/ })).toBeVisible()
  await group.getByRole('button', { name: 'Comparar despesas' }).click()
  await expect(group.getByRole('row', { name: /Com Live.*Cenário aplicado/ })).toBeVisible()
  await expect(group.getByRole('heading', { name: 'Resultado por desconto' })).toHaveCount(0)
  await group.getByRole('button', { name: 'Ver produtos', exact: true }).click()
  await expect(group.getByText('Camiseta clara', { exact: true }).last()).toBeVisible()
  await expect(group.getByText('Camiseta escura', { exact: true }).last()).toBeVisible()
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await group.getByRole('button', { name: 'Copiar preço' }).click()
  await expect(group.getByText('Preço copiado!')).toBeVisible()
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe('17,50')
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  await page.screenshot({ path: testInfo.outputPath('precificacao-escura.png'), fullPage: true })

  await group.getByRole('link', { name: 'Simular preço' }).first().click()
  await page.getByLabel('Ganho desejado', { exact: true }).fill('4')
  await page.getByRole('button', { name: 'Calcular', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Resultado da simulação' }).getByText('Preço mínimo para anunciar')).toBeVisible()
  await page.reload()
  await expect(page.locator('.op')).toHaveAttribute('data-theme', 'dark')
  await expect(page.locator('.op')).toHaveAttribute('data-economy', 'true')
  await page.getByRole('link', { name: 'Administração' }).click()
  await expect(page.getByRole('heading', { name: /Olá, Carla/ })).toBeVisible()
})

test('cadastra e duplica composição com as dependências no formulário', async ({ page, request }, testInfo) => {
  test.setTimeout(75_000)
  await account(page, request, 'produto-' + testInfo.project.name)
  await page.getByRole('link', { name: 'Cadastrar produto' }).click()
  await page.getByLabel('Nome do produto').fill('Camiseta operacional')
  await page.getByLabel('Código ou SKU (opcional)').fill('CAM-01')
  const next = page.getByRole('button', { name: 'Continuar', exact: true })
  await next.click()
  const createMaterial = page.getByRole('button', { name: 'Cadastrar material', exact: true })
  await createMaterial.click()
  let drawer = page.getByRole('dialog', { name: 'Novo material' })
  await drawer.getByLabel('Nome do material').fill('Rascunho descartado')
  await page.keyboard.press('Escape')
  await expect(drawer.getByText('Você tem alterações não salvas. Deseja sair mesmo assim?')).toBeVisible()
  await drawer.getByRole('button', { name: 'Sair sem salvar' }).click()
  await expect(createMaterial).toBeFocused()
  await createMaterial.click()
  await drawer.getByLabel('Nome do material').fill('Malha de algodão')
  await drawer.getByLabel('Valor pago').fill('70,00')
  await drawer.getByLabel('Quantidade inclusa nesse valor').fill('1')
  await drawer.getByLabel('Unidade de medida').selectOption('kg')
  await drawer.getByRole('button', { name: 'Salvar e adicionar' }).click()
  const wizardPanel = page.locator('.op-wizard > .op-panel:not(.op-wizard-summary)')
  await expect(wizardPanel.getByRole('status')).toHaveText('Material salvo e adicionado ao produto.')
  const consumption = page.getByLabel('Unidade de consumo')
  await expect(consumption.locator('option[value="m"]')).toHaveCount(0)
  await consumption.selectOption('g')
  await expect(page.getByLabel('Quantidade utilizada')).toHaveValue('')
  await page.getByLabel('Quantidade utilizada').fill('125')
  await expect(page.getByRole('complementary', { name: 'Resumo de custos' }).getByText('R$ 8,75').first()).toBeVisible()
  await page.getByRole('button', { name: /Etapa 1: Identificação do produto, concluída/ }).click()
  await expect(page.getByLabel('Nome do produto')).toHaveValue('Camiseta operacional')
  await next.click()
  await expect(page.getByLabel('Quantidade utilizada')).toHaveValue('125')
  await next.click()
  await page.getByRole('button', { name: 'Cadastrar etapa de produção' }).click()
  drawer = page.getByRole('dialog', { name: 'Nova etapa de produção' })
  await drawer.getByLabel('Nome da etapa').fill('Estamparia')
  await drawer.getByLabel('Custo por unidade (R$)').fill('2,50')
  await drawer.getByRole('button', { name: 'Salvar e adicionar' }).click()
  await expect(page.getByText('Etapa salva e adicionada ao produto.')).toBeVisible()
  await page.getByLabel('Quantidade utilizada').fill('2')
  await next.click()
  await page.getByRole('button', { name: 'Cadastrar regra', exact: true }).click()
  drawer = page.getByRole('dialog', { name: 'Nova regra de preço' })
  await drawer.getByLabel('Nome da regra').fill('Ganho de quatro reais')
  await drawer.getByLabel('Como calcular o preço').selectOption('fixed_addition')
  await drawer.getByLabel('Valor adicional', { exact: true }).fill('4')
  await drawer.getByRole('button', { name: 'Salvar e selecionar' }).click()
  await next.click()
  await expect(page.getByRole('complementary', { name: 'Resumo de custos' }).getByText('R$ 17,75')).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('cadastro-claro.png'), fullPage: true })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  await page.getByRole('button', { name: 'Salvar produto', exact: true }).click()
  await expect(page.getByText('Produto cadastrado com sucesso.')).toBeVisible()
  const row = page.getByRole('row', { name: /Camiseta operacional/ })
  await expect(row.getByText('R$ 17,75')).toBeVisible()
  await row.getByRole('button', { name: 'Mais ações para Camiseta operacional' }).click()
  await row.getByRole('link', { name: 'Duplicar produto' }).click()
  await expect(page.getByLabel('Código ou SKU (opcional)')).toHaveValue('')
  await page.getByLabel('Nome do produto').fill('Outra camiseta')
  await next.click()
  await expect(page.getByLabel('Quantidade utilizada')).toHaveValue(/^125(,0+)?$/)
  await next.click()
  await expect(page.getByLabel('Quantidade utilizada')).toHaveValue(/^2(,0+)?$/)
  await next.click()
  await expect(page.getByRole('heading', { name: 'Ganho de quatro reais' })).toBeVisible()
  await next.click()
  await page.getByRole('button', { name: 'Salvar produto', exact: true }).click()
  await expect(page.getByRole('row', { name: /Outra camiseta/ })).toBeVisible()
  await page.getByRole('link', { name: 'Insumos', exact: true }).click()
  await page.getByRole('button', { name: 'Editar Malha de algodão' }).click()
  await page.getByLabel('Valor pago').fill('72')
  await page.getByRole('button', { name: 'Salvar alterações' }).click()
  const confirm = page.getByRole('dialog', { name: 'Confirmar alteração do material' })
  await expect(confirm.getByRole('heading', { name: 'Confirmar alteração do material' })).toBeVisible()
  await expect(confirm.getByText('2', { exact: true })).toBeVisible()
  const beforeBox = await confirm.boundingBox()
  await confirm.getByRole('button', { name: 'Voltar ao formulário' }).click()
  const editMaterial = page.getByRole('dialog', { name: 'Editar material' })
  await expect(editMaterial.getByLabel('Valor pago')).toHaveValue('72,00')
  await editMaterial.getByRole('button', { name: 'Salvar alterações' }).click()
  await expect(confirm.getByRole('heading', { name: 'Confirmar alteração do material' })).toBeVisible()
  const afterBox = await confirm.boundingBox()
  expect(afterBox?.height).toBe(beforeBox?.height)
  await confirm.getByRole('button', { name: 'Confirmar e salvar' }).click()
  await expect(page.getByText('Alterações salvas.')).toBeVisible()
  await page.getByRole('link', { name: 'Produtos', exact: true }).click()
  await expect(page.getByRole('row', { name: /Outra camiseta/ }).getByText('R$ 18,00')).toBeVisible()
})


test('mantém estável a confirmação de impacto entre zero e quatro produtos', async ({ page, request }, testInfo) => {
  test.setTimeout(90_000)

  const headers = await account(page, request, 'impacto-' + testInfo.project.name)

  await page.goto('/operacao/configuracoes?aba=aparencia')
  await page.getByRole('radio', { name: 'Claro', exact: true }).check()

  async function create(path: string, data: object) {
    const response = await request.post('/api' + path, { headers, data })
    expect(response.status(), await response.text()).toBe(201)
    return response.json()
  }

  const material = await create('/materials', {
    name: 'Tecido do impacto',
    purchase_unit_code: 'm',
    purchase_quantity: '1',
    purchase_cost: '70',
  })

  const productIds: string[] = []
  let previousSize: { width: number; height: number } | undefined
  let previousCount: number | undefined

  await page.route('**/api/dependencies/impact/material/**', async route => {
    await new Promise(resolve => setTimeout(resolve, 250))
    await route.continue()
  })

  await page.emulateMedia({ reducedMotion: 'reduce' })

  for (let count = 0; count <= 4; count++) {
    if (productIds.length < count) {
      const created = await create('/operational/products', {
        name: `Produto de impacto ${count}`,
        materials: [{ material_id: material.id, quantity: '1', unit_code: 'm' }],
        production_stages: [],
      })

      productIds.push(created.id)
    }

    if (count === 2) {
      await page.goto('/operacao/configuracoes?aba=aparencia')
      await page.getByRole('radio', { name: 'Escuro', exact: true }).check()

      await page.goto('/operacao/configuracoes?aba=desempenho')
      await page.getByRole('checkbox', { name: 'Modo econômico' }).check()

      await expect(page.locator('.op')).toHaveAttribute('data-economy', 'true')
    }

    await page.goto('/operacao/insumos')
    await page.getByRole('button', { name: 'Editar Tecido do impacto' }).click()

    const dialog = page.getByRole('dialog', { name: 'Editar material' })
    const current = 71 + count

    await dialog.getByLabel('Valor pago').fill(String(current))
    await dialog.getByRole('button', { name: 'Salvar alterações' }).click()

    await expect(
      dialog.getByRole('status').filter({ hasText: 'Consultando produtos afetados' })
    ).toBeVisible()

    if (count === 0) {
      await expect(
        page.getByRole('dialog', { name: 'Confirmar alteração do material' })
      ).toHaveCount(0)

      await expect(
        page.getByRole('status').filter({ hasText: 'salvas.' })
      ).toBeVisible()

      continue
    }

    const confirmDialog = page.getByRole('dialog', {
      name: 'Confirmar alteração do material',
    })

    await expect(confirmDialog).toBeVisible()

    await expect(
      confirmDialog.locator('.op-impact-body p').first()
    ).toContainText(`${count} ${count === 1 ? 'produto ativo' : 'produtos ativos'}`)

    if (count <= 3) {
      await expect(
        confirmDialog.getByText(`Listar produtos afetados (${count})`, { exact: true })
      ).toBeVisible()
    }

    const size = await confirmDialog.boundingBox()

    const diagnostic = await confirmDialog.evaluate((dialog, context) => {
      const lineTargets = [
        ...dialog.querySelectorAll('.op-impact-body p, .op-impact-trigger, .op-actions button'),
      ]
      const textDetails = lineTargets.map(element => {
        const style = getComputedStyle(element)
        const range = document.createRange()
        range.selectNodeContents(element)
        const fragments = [...range.getClientRects()]
        const lineRects = [...new Set(fragments.map(rect => rect.y))].map(y => {
          const line = fragments.filter(rect => rect.y === y)
          const left = Math.min(...line.map(rect => rect.left))
          const right = Math.max(...line.map(rect => rect.right))
          const top = Math.min(...line.map(rect => rect.top))
          const bottom = Math.max(...line.map(rect => rect.bottom))
          return { x: left, y: top, width: right - left, height: bottom - top }
        })
        const rect = element.getBoundingClientRect()
        return {
          tag: element.tagName.toLowerCase(),
          className: typeof element.className === 'string' ? element.className : '',
          text: element.textContent?.trim() ?? '',
          fontFamily: style.fontFamily,
          fontSize: style.fontSize,
          fontWeight: style.fontWeight,
          lineHeight: style.lineHeight,
          width: rect.width,
          height: rect.height,
          lineRects,
        }
      })

      return {
        currentCount: context.currentCount,
        previousCount: context.previousCount,
        currentBox: context.currentBox,
        previousBox: context.previousBox,
        widthDifference: context.currentBox && context.previousBox
          ? Math.abs(context.currentBox.width - context.previousBox.width)
          : null,
        heightDifference: context.currentBox && context.previousBox
          ? Math.abs(context.currentBox.height - context.previousBox.height)
          : null,
        viewport: {
          innerWidth: window.innerWidth,
          innerHeight: window.innerHeight,
          documentWidth: document.documentElement.getBoundingClientRect().width,
          devicePixelRatio: window.devicePixelRatio,
        },
        fonts: {
          status: document.fonts.status,
          checkSystemUi: document.fonts.check('15px system-ui'),
          checkSansSerif: document.fonts.check('15px sans-serif'),
        },
        dialogText: (dialog as HTMLDialogElement).innerText,
        textDetails,
      }
    }, {
      currentCount: count,
      previousCount,
      currentBox: size,
      previousBox: previousSize,
    })

    console.log(`[impact-modal-diagnostic] ${JSON.stringify(diagnostic)}`)

    expect(size).not.toBeNull()

    if (previousSize && size) {
      expect(Math.abs(size.width - previousSize.width)).toBeLessThan(1)
      expect(Math.abs(size.height - previousSize.height)).toBeLessThan(1)
    }

    if (!size) throw new Error('Impact dialog is not laid out')

    previousSize = size
    previousCount = count

    const viewport = page.viewportSize()!

    const documentWidth = await page.evaluate(
      () => document.documentElement.getBoundingClientRect().width
    )

    if (testInfo.project.name === 'mobile') {
      expect(Math.abs(size.y + size.height - viewport.height)).toBeLessThan(2)
    } else {
      expect(Math.abs(size.x + size.width / 2 - documentWidth / 2)).toBeLessThan(2)
    }

    const actions = await confirmDialog
      .locator('.op-impact-confirm > .op-actions')
      .boundingBox()

    expect(actions).not.toBeNull()

    expect(
      Math.abs((actions!.y + actions!.height) - (size.y + size.height))
    ).toBeLessThan(24)

    if (count > 3) {
      await expect(
        confirmDialog.getByText('Listar produtos afetados (4)', { exact: true })
      ).toBeVisible()
    }

    if (count === 1 || count === 2) {
      const theme = count === 1 ? 'claro' : 'escuro'

      await page.screenshot({
        path: testInfo.outputPath(`impacto-material-${testInfo.project.name}-${theme}.png`),
      })
    }

    await confirmDialog
      .getByRole('button', { name: 'Confirmar e salvar' })
      .click()

    await expect(page.getByText('Alterações salvas.')).toBeVisible()
  }

  await create('/marketplace-fee-profiles', {
    bands: [
      {
        minimum_price: '0',
        maximum_price: null,
        commission_percent: '10',
        fixed_fee: '1',
      },
    ],
  })

  await page.goto('/operacao/configuracoes?aba=taxas')

  await page.getByLabel('Taxa percentual obrigatória').fill('2')
  await page.getByRole('button', { name: 'Salvar taxas' }).click()

  await expect(
    page.getByRole('heading', { name: 'Conferir impacto das taxas' })
  ).toBeVisible()

  await expect(page.getByLabel('Taxa percentual obrigatória')).toHaveValue('2')

  await expect(
    page.locator('.op-impact-body p').first()
  ).toContainText('4 produtos ativos')

  await expect(page.getByLabel('Taxa percentual obrigatória')).toHaveValue('2')

  await page.getByRole('button', { name: 'Confirmar e salvar' }).click()

  await expect(page.getByText('Alterações salvas.')).toBeVisible()
})


test('consulta dependências na área operacional e retorna à listagem selecionada', async ({ page, request }, testInfo) => {
  const headers = await account(page, request, 'dependencias-' + testInfo.project.name)
  const materialResponse = await request.post('/api/materials', { headers, data: {
    name: 'Tecido consultável', purchase_unit_code: 'm', purchase_quantity: '1', purchase_cost: '20',
  } })
  expect(materialResponse.status()).toBe(201)
  const material = await materialResponse.json()
  const productResponse = await request.post('/api/operational/products', { headers, data: {
    name: 'Bolsa relacionada', materials: [{ material_id: material.id, quantity: '1', unit_code: 'm' }], production_stages: [],
  } })
  expect(productResponse.status()).toBe(201)

  await page.goto('/operacao/insumos?tab=material')
  await page.getByRole('link', { name: '1', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/operacao/dependencias/material/${material.id}`))
  await expect(page.getByRole('heading', { name: 'Registros relacionados a Tecido consultável' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Bolsa relacionada' })).toBeVisible()
  await page.getByRole('link', { name: 'Voltar' }).click()
  await expect(page).toHaveURL(/\/operacao\/insumos\?tab=material/)
  await expect(page.getByRole('button', { name: 'Ativos' })).toHaveAttribute('aria-current', 'page')
  await expect(page.getByRole('row', { name: /Tecido consultável/ })).toBeVisible()
})

test('preserva a simulação personalizada durante recálculos lentos nos temas e larguras operacionais', async ({ page, request }, testInfo) => {
  test.setTimeout(90_000)
  const headers = await account(page, request, 'simulacao-estavel-' + testInfo.project.name)
  async function create(path: string, data: object) {
    const response = await request.post('/api' + path, { headers, data })
    expect(response.status(), await response.text()).toBe(201)
    return response.json()
  }

  const material = await create('/materials', {
    name: 'Tecido de teste', purchase_unit_code: 'm', purchase_quantity: '1.000000', purchase_cost: '20.00',
  })
  const rule = await create('/pricing-rules', {
    name: 'Acréscimo de teste', strategy_key: 'markup_percent', parameters: { percentage: '30', rounding: 'none' },
  })
  const profile = await create('/marketplace-fee-profiles', { bands: [
    { minimum_price: '0', maximum_price: null, commission_percent: '10', fixed_fee: '4' },
  ] })
  expect(profile.id).toBeTruthy()
  const product = await create('/operational/products', {
    name: 'Bolsa estável', sku: 'BOLSA-01', pricing_rule_id: rule.id,
    materials: [{ material_id: material.id, quantity: '0.5', unit_code: 'm' }], production_stages: [],
  })

  await page.goto('/operacao/configuracoes?aba=aparencia')
  await page.getByRole('radio', { name: 'Escuro', exact: true }).check()
  await expect(page.locator('.op')).toHaveAttribute('data-theme', 'dark')
  await page.goto(`/operacao/precificacao?produto=${product.id}`)

  const delayedDiscounts: string[] = []
  const requestedDiscounts: string[] = []
  let failedDiscount: string | undefined
  await page.route('**/api/catalog-simulation/preview', async route => {
    const body = route.request().postDataJSON() as { discounts?: string[] }
    const discount = body.discounts?.[0]
    if (discount != null) requestedDiscounts.push(discount)
    if (discount === '15' || discount === '20') {
      delayedDiscounts.push(discount)
      await new Promise(resolve => setTimeout(resolve, 900))
      try { await route.continue() } catch { /* A latest request may abort this one. */ }
      return
    }
    if (discount === '5') {
      failedDiscount = discount
      await new Promise(resolve => setTimeout(resolve, 700))
      await route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'simulated failure' }) })
      return
    }
    await route.continue()
  })

  const panel = page.getByRole('region', { name: 'Resultado da simulação' })
  await expect(panel).toBeVisible()
  await expect(panel.locator('.op-result-primary dd').first()).not.toHaveText('—')
  const initialGain = await panel.locator('.op-result-primary dd').first().textContent()
  await panel.evaluate(element => element.setAttribute('data-stability-check', 'mounted'))
  const discount = page.getByLabel('Desconto da promoção')
  await discount.fill('15')
  await expect(panel.getByRole('status')).toContainText('Atualizando resultado')
  const spinner = panel.locator('.op-loading-spinner')
  await expect(spinner).toBeVisible()
  const darkSpinner = await spinner.boundingBox()
  expect(darkSpinner?.width).toBeGreaterThanOrEqual(20)
  expect(darkSpinner?.height).toBeGreaterThanOrEqual(20)
  expect(await spinner.evaluate(element => getComputedStyle(element).color)).toBe('rgb(52, 211, 153)')
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor)).toBe('rgb(16, 18, 20)')
  await expect(panel).toHaveAttribute('aria-busy', 'true')
  await expect(panel).toHaveAttribute('data-stability-check', 'mounted')
  await expect(panel.locator('.op-result-primary dd').first()).toHaveText(initialGain || '')
  await expect(discount).toBeFocused()
  const scrollPosition = await page.evaluate(() => window.scrollY)
  await page.waitForTimeout(200)
  expect(await page.evaluate(() => window.scrollY)).toBe(scrollPosition)
  await expect.poll(() => delayedDiscounts.length).toBe(1)
  await expect(panel).toHaveAttribute('aria-busy', 'false')
  await expect(spinner).toHaveCount(0)
  await expect(panel).toHaveAttribute('data-stability-check', 'mounted')
  const lastSuccessfulGain = await panel.locator('.op-result-primary dd').first().textContent()

  await discount.fill('')
  await expect(panel.getByRole('status')).toContainText('parâmetros atuais estão incompletos')
  await expect(panel).toHaveAttribute('aria-busy', 'false')
  await expect(discount).toBeFocused()

  await discount.fill('5')
  await expect.poll(() => failedDiscount).toBe('5')
  await expect(panel.getByRole('alert')).toBeVisible()
  await expect(panel.getByRole('alert').getByRole('button', { name: 'Tentar novamente' })).toBeVisible()
  await expect(panel.locator('.op-result-primary dd').first()).toHaveText(lastSuccessfulGain || '')
  await expect(panel).toHaveAttribute('data-stability-check', 'mounted')
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  await page.screenshot({ path: testInfo.outputPath('simulacao-escura-atualizando.png'), fullPage: true })

  await page.goto('/operacao/configuracoes?aba=desempenho')
  await page.getByRole('checkbox', { name: 'Modo econômico' }).check()
  await page.goto(`/operacao/precificacao?produto=${product.id}`)
  await expect(page.locator('.op')).toHaveAttribute('data-economy', 'true')
  const economicalDiscount = page.getByLabel('Desconto da promoção')
  const requestCount = requestedDiscounts.length
  await economicalDiscount.fill('20')
  await page.waitForTimeout(500)
  expect(requestedDiscounts).toHaveLength(requestCount)
  await page.getByRole('button', { name: 'Calcular', exact: true }).click()
  await expect.poll(() => requestedDiscounts.length).toBe(requestCount + 1)
  await expect(panel).toBeVisible()
  await expect(panel.locator('.op-loading-spinner')).toBeVisible()
  expect(await panel.locator('.op-loading-spinner').evaluate(element => getComputedStyle(element).color)).toBe('rgb(52, 211, 153)')
  expect(await panel.locator('.op-loading-spinner').evaluate(element => getComputedStyle(element).animationName)).toBe('none')
  await expect(panel).toHaveAttribute('aria-busy', 'true')
  await expect(panel).toHaveAttribute('aria-busy', 'false', { timeout: 5000 })

  await page.goto('/operacao/configuracoes?aba=aparencia')
  await page.getByRole('radio', { name: 'Claro', exact: true }).check()
  await page.goto(`/operacao/precificacao?produto=${product.id}`)
  await expect(page.locator('.op')).toHaveAttribute('data-theme', 'light')
  const lightDiscount = page.getByLabel('Desconto da promoção')
  await lightDiscount.fill('20')
  await page.getByRole('button', { name: 'Calcular', exact: true }).click()
  await expect(panel.locator('.op-loading-spinner')).toBeVisible()
  expect(await panel.locator('.op-loading-spinner').evaluate(element => getComputedStyle(element).color)).toBe('rgb(4, 120, 87)')
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor)).toBe('rgb(244, 246, 249)')
  await expect(panel).toHaveAttribute('aria-busy', 'false', { timeout: 5000 })
  await expect(page.getByRole('region', { name: 'Resumo do produto' })).toBeVisible()
  await page.route('**/api/operational/products/preview', async route => {
    await new Promise(resolve => setTimeout(resolve, 700))
    await route.continue()
  })
  await page.goto('/operacao/configuracoes?aba=desempenho')
  await page.getByRole('checkbox', { name: 'Modo econômico' }).uncheck()
  const summary = page.getByRole('complementary', { name: 'Resumo de custos' })
  for (const theme of ['light', 'dark']) {
    await page.emulateMedia({ reducedMotion: theme === 'dark' ? 'reduce' : 'no-preference' })
    if (theme === 'dark') {
      await page.goto('/operacao/configuracoes?aba=aparencia')
      await page.getByRole('radio', { name: 'Escuro', exact: true }).check()
    }
    await page.goto(`/operacao/produtos/${product.id}`)
    await expect(page.locator('.op')).toHaveAttribute('data-theme', theme)
    await expect(summary.locator('.op-loading-spinner')).toBeVisible()
    const pendingSummary = await summary.boundingBox()
    expect(await summary.locator('.op-loading-spinner').evaluate(element => getComputedStyle(element).color))
      .toBe(theme === 'dark' ? 'rgb(52, 211, 153)' : 'rgb(4, 120, 87)')
    expect(await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor))
      .toBe(theme === 'dark' ? 'rgb(16, 18, 20)' : 'rgb(244, 246, 249)')
    expect(await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme)).toBe(theme)
    expect(await summary.locator('.op-loading-spinner').evaluate(element => getComputedStyle(element).animationName))
      .toBe(theme === 'dark' ? 'none' : 'op-result-spin')
    await expect(summary.locator('.op-loading-spinner')).toHaveCount(0)
    const settledSummary = await summary.boundingBox()
    expect(pendingSummary && settledSummary && Math.abs(pendingSummary.height - settledSummary.height)).toBeLessThan(2)
  }
  await page.goto('/operacao/configuracoes?aba=aparencia')
  await page.getByRole('radio', { name: 'Claro', exact: true }).check()
  await page.goto(`/operacao/precificacao?produto=${product.id}`)
  if (testInfo.project.name === 'desktop') {
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
    await expect.poll(async () => {
      const form = await page.locator('.op-custom-form').boundingBox()
      const result = await page.getByRole('region', { name: 'Resultado da simulação' }).boundingBox()
      return Boolean(form && result && form.x + form.width <= result.x)
    }).toBe(true)
    await page.screenshot({ path: testInfo.outputPath('simulacao-clara-desktop.png'), fullPage: true })
    await page.setViewportSize({ width: 1024, height: 768 })
    await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
    await expect.poll(async () => {
      const form = await page.locator('.op-custom-form').boundingBox()
      const result = await page.getByRole('region', { name: 'Resultado da simulação' }).boundingBox()
      return Boolean(form && result && form.x + form.width <= result.x)
    }).toBe(true)
    await page.screenshot({ path: testInfo.outputPath('simulacao-clara-notebook.png'), fullPage: true })
  } else {
    await expect(page.locator('.op-custom-form')).toBeVisible()
    await expect(page.getByRole('region', { name: 'Resultado da simulação' })).toBeVisible()
    const mobileForm = await page.locator('.op-custom-form').boundingBox()
    const mobileResult = await page.getByRole('region', { name: 'Resultado da simulação' }).boundingBox()
    expect(mobileForm && mobileResult && mobileForm.y + mobileForm.height <= mobileResult.y).toBe(true)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    await page.screenshot({ path: testInfo.outputPath('simulacao-clara-mobile.png'), fullPage: true })
  }
})
