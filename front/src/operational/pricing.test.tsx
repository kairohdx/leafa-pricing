import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { AuthProvider } from '../auth/AuthProvider'
import { Pricing } from './Pricing'
import { defaultSimulation, discountSteps, PreferencesContext } from './preferences'
import { comparisons } from './simulation'

const fetchMock = vi.fn<typeof fetch>()
const profile = {
  id: 'fee', conditional_expenses: [{ name: 'Live', percent: '10', fixed_amount: '0', percent_cap: null }],
}
const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })

function groupPage(discount: string, productCount = 12) {
  return json({
    items: [{ group_id: 'group', product_id: 'product', product_name: 'Camiseta', product_count: productCount, total_cost: '10',
      reference_price: '20', estimated_gain: discount === '90' ? '-8.00' : '5.00', pricing_rule_id: 'rule', reason: null }],
    total: 1, total_products: productCount, page: 1, page_size: 20, total_pages: 1, marketplace_profile_id: 'fee',
  })
}

function previewSettlement(discount: string, gain: string) {
  return {
    discount_percent: discount, effective_price: '12.16', commission: '0', fixed_fee: '0',
    mandatory_percent_fee: '0', mandatory_fixed_fee: '0', total_fees: '0', estimated_gain: gain,
    estimated_receipt: '12.16', gain_after_all_conditional_expenses: gain, conditional_expenses: [],
    conditional_scenarios: [],
  }
}

function groupPreview(totalCost: string, rowDiscount = '25') {
  const conditional = { ...previewSettlement('25', '3'), name: 'Com Live' }
  const normal = { ...previewSettlement(rowDiscount, '5'), conditional_scenarios: [conditional] }
  return json({
    marketplace_profile_id: 'fee',
    items: [{
      reason: null, costs: { total_cost: totalCost }, reference_price: '20', announced_price_used: '20',
      pricing_rule_id: 'rule', scenarios: [normal, previewSettlement('30', '2')], recommendation: null,
      discount_limits: {
        break_even: { maximum_discount_percent: '34.12999', target_gain: '0' },
        target_gain: { maximum_discount_percent: '31.876', target_gain: '1' },
      },
    }],
  })
}

function mount(economy: boolean, initialEntry = '/') {
  render(<MemoryRouter initialEntries={[initialEntry]}><AuthProvider><PreferencesContext.Provider value={{
    theme: 'light', setTheme: vi.fn(), economy, setEconomy: vi.fn(), simulation: defaultSimulation, setSimulation: vi.fn(),
  }}><Pricing /></PreferencesContext.Provider></AuthProvider></MemoryRouter>)
}

function fallback(path: RequestInfo | URL) {
  if (String(path).endsWith('/auth/me')) return json({ id: 'u', role: 'admin' })
  if (String(path).endsWith('/companies/me')) return json({ id: 'c' })
  return json([profile])
}

beforeEach(() => {
  sessionStorage.setItem('leafa.session', JSON.stringify({ access_token: 'token', expires_at: new Date(Date.now() + 60000).toISOString() }))
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => { fetchMock.mockReset(); vi.unstubAllGlobals() })

it('keeps the applied discount and expenses visible until the economy request succeeds', async () => {
  let finish!: (response: Response) => void
  const requested = vi.fn()
  fetchMock.mockImplementation(async (path, options) => {
    if (!String(path).endsWith('/operational/pricing/groups')) return fallback(path)
    const body = JSON.parse(options?.body as string)
    requested(body)
    return body.discount === '90' ? new Promise(resolve => { finish = resolve }) : groupPage(body.discount)
  })
  mount(true)
  expect(await screen.findByText('12 produtos vinculados')).toBeVisible()
  fireEvent.change(screen.getByLabelText('Desconto global'), { target: { value: '90' } })
  await userEvent.click(screen.getByText('Despesas'))
  await userEvent.click(await screen.findByRole('checkbox', { name: /Live/ }))
  expect(screen.getByText('Você alterou alguns valores. Calcule novamente para atualizar o resultado.')).toBeVisible()
  expect(requested.mock.calls.filter(([data]) => data.discount === '90')).toHaveLength(0)
  await userEvent.click(screen.getByRole('button', { name: 'Aplicar' }))
  await waitFor(() => expect(requested).toHaveBeenLastCalledWith(expect.objectContaining({ discount: '90', page_size: 10, expenses: profile.conditional_expenses })))
  expect(screen.getByText('Ganho com 25%')).toBeVisible()
  await act(async () => finish(groupPage('90')))
  expect(await screen.findByText('Ganho com 90%')).toBeVisible()
  expect(screen.getByText(/Prejuízo/)).toBeVisible()
})

it('ignores an earlier response that arrives after the new discount', async () => {
  let finishOld!: (response: Response) => void
  let oldSignal: AbortSignal | undefined
  fetchMock.mockImplementation(async (path, options) => {
    if (!String(path).endsWith('/operational/pricing/groups')) return fallback(path)
    const { discount } = JSON.parse(options?.body as string)
    if (discount === '60') {
      oldSignal = options?.signal ?? undefined
      return new Promise(resolve => { finishOld = resolve })
    }
    return groupPage(discount)
  })
  mount(false)
  expect(await screen.findByText('Ganho com 25%')).toBeVisible()
  const input = screen.getByLabelText('Desconto global')
  fireEvent.change(input, { target: { value: '60' } })
  await waitFor(() => expect(oldSignal).toBeDefined())
  fireEvent.change(input, { target: { value: '90' } })
  expect(await screen.findByText('Ganho com 90%')).toBeVisible()
  expect(oldSignal?.aborted).toBe(true)
  await act(async () => finishOld(groupPage('60')))
  expect(screen.queryByText('Ganho com 60%')).not.toBeInTheDocument()
  expect(screen.getByText('Ganho com 90%')).toBeVisible()
})

it('includes the exact endpoints and applied discount without creating all expense combinations', () => {
  expect(discountSteps('0', '60', '25', '90')).toEqual(['0', '25', '50', '60', '90'])
  expect(discountSteps('0', '60', '25', '50.000000')).toEqual(['0', '25', '50', '60'])
  expect(discountSteps('0', '100', '1', '25')).toBeNull()
  const expenses = ['Live', 'Frete', 'Afiliados'].map(name => ({ name, percent: '1', fixed_amount: '0', percent_cap: null }))
  expect(comparisons(expenses).map(row => row.expenses.map(expense => expense.name))).toEqual([
    ['Live'], ['Frete'], ['Afiliados'], ['Live', 'Frete'], ['Live', 'Frete', 'Afiliados'],
  ])
})

it('sends a typed temporary markup-with-fees override to the catalog simulation', async () => {
  const product = { id: 'product', name: 'Camiseta', sku: null, pricing_rule_id: null }
  const pricingPreview = {
    marketplace_profile_id: 'fee',
    items: [{
      reason: null,
      costs: { total_cost: '10' },
      reference_price: null,
      announced_price_used: null,
      pricing_rule_id: null,
      scenarios: [{
        discount_percent: '25',
        effective_price: '10',
        commission: '1',
        fixed_fee: '0',
        mandatory_percent_fee: '0',
        mandatory_fixed_fee: '0',
        total_fees: '1',
        estimated_gain: '0',
        estimated_receipt: '9',
        gain_after_all_conditional_expenses: '0',
        conditional_expenses: [],
        conditional_scenarios: [],
      }],
      recommendation: null,
      discount_limits: null,
    }],
  }
  fetchMock.mockImplementation(async (path) => {
    const url = String(path)
    if (url.endsWith('/marketplace-fee-profiles')) return json([profile])
    if (url.includes('/products?')) return json({ items: [product], total: 1, page: 1, page_size: 10, total_pages: 1, has_next: false, has_previous: false })
    if (url.endsWith('/products/product')) return json(product)
    if (url.endsWith('/catalog-simulation/preview')) return json(pricingPreview)
    return fallback(path)
  })

  const person = userEvent.setup()
  mount(false, '/?aba=personalizada')
  await person.click(await screen.findByRole('button', { name: 'Camiseta' }))
  expect(screen.getByRole('button', { name: /Trocar produto/ })).toBeVisible()
  await person.click(await screen.findByLabelText('Usar uma regra temporária'))
  await person.selectOptions(screen.getByLabelText('Como calcular o preço'), 'markup_fees')
  await person.clear(screen.getByLabelText('Acréscimo sobre custo total (%)'))
  await person.type(screen.getByLabelText('Acréscimo sobre custo total (%)'), '30')

  await waitFor(() => {
    const request = fetchMock.mock.calls.find(([path, options]) => {
      if (!String(path).endsWith('/catalog-simulation/preview')) return false
      return JSON.parse(String(options?.body)).pricing_override?.strategy_key === 'markup_fees'
    })
    expect(request).toBeDefined()
    expect(JSON.parse(String(request?.[1]?.body))).toEqual(expect.objectContaining({
      pricing_override: {
        strategy_key: 'markup_fees',
        parameters: { percentage: '30', rounding: 'none' },
      },
    }))
  })

  fireEvent.change(screen.getByLabelText('Desconto da promoção'), { target: { value: 'inválido' } })
  expect(screen.getByRole('region', { name: 'Resultado da simulação' })).toHaveAttribute('aria-busy', 'false')
  expect(screen.getByRole('status')).toHaveTextContent(/incompletos/i)
  expect(screen.queryByText('Calculando preços...')).not.toBeInTheDocument()
})

it('sends a temporary fixed-gain goal without requiring a separate simulation target', async () => {
  const product = { id: 'product', name: 'Camiseta', sku: null, pricing_rule_id: null }
  fetchMock.mockImplementation(async (path) => {
    const url = String(path)
    if (url.endsWith('/marketplace-fee-profiles')) return json([profile])
    if (url.includes('/products?')) return json({ items: [product], total: 1, page: 1, page_size: 10, total_pages: 1, has_next: false, has_previous: false })
    if (url.endsWith('/catalog-simulation/preview')) return json({ marketplace_profile_id: 'fee', items: [] })
    return fallback(path)
  })

  const person = userEvent.setup()
  mount(false, '/?aba=personalizada')
  await person.click(await screen.findByRole('button', { name: 'Camiseta' }))
  await person.click(await screen.findByLabelText('Qual preço preciso cobrar para atingir meu ganho'))
  await person.click(await screen.findByLabelText('Usar uma regra temporária'))
  await person.selectOptions(screen.getByLabelText('Como calcular o preço'), 'fixed_gain')
  const gain = await screen.findByLabelText('Quanto deseja ganhar por unidade? (R$)')
  await person.type(gain, '2.60')

  await waitFor(() => {
    const request = fetchMock.mock.calls.find(([path, options]) => {
      if (!String(path).endsWith('/catalog-simulation/preview')) return false
      return JSON.parse(String(options?.body)).pricing_override?.strategy_key === 'fixed_gain'
    })
    expect(request).toBeDefined()
    expect(JSON.parse(String(request?.[1]?.body))).toEqual(expect.objectContaining({
      target_gain: null,
      pricing_override: {
        strategy_key: 'fixed_gain',
        parameters: { gain: '2.60', rounding: 'none' },
      },
    }))
  })
})

it('switches objectives without losing values and sends only active objective inputs', async () => {
  const product = { id: 'product', name: 'Camiseta', sku: 'CAM-01', pricing_rule_id: null }
  const requests: Record<string, unknown>[] = []
  fetchMock.mockImplementation(async (path, options) => {
    const url = String(path)
    if (url.endsWith('/marketplace-fee-profiles')) return json([profile])
    if (url.includes('/products?')) return json({ items: [product], total: 1, page: 1, page_size: 10, total_pages: 1, has_next: false, has_previous: false })
    if (url.endsWith('/products/product')) return json(product)
    if (url.endsWith('/catalog-simulation/preview')) {
      requests.push(JSON.parse(String(options?.body)))
      return groupPreview('10')
    }
    return fallback(path)
  })

  const person = userEvent.setup()
  mount(false, '/?aba=personalizada')
  await person.click(await screen.findByRole('button', { name: /Camiseta.*CAM-01/ }))
  const announced = await screen.findByLabelText('Preço anunciado')
  const discount = screen.getByLabelText('Desconto da promoção')
  const estimateGain = screen.getByLabelText('Quanto ganho com determinado preço')
  const findPrice = screen.getByLabelText('Qual preço preciso cobrar para atingir meu ganho')
  expect(estimateGain).toBeChecked()
  expect(screen.queryByRole('textbox', { name: 'Ganho desejado' })).not.toBeInTheDocument()

  await person.type(announced, '43')
  await person.clear(discount)
  await person.type(discount, '15')
  await findPrice.click()
  expect(screen.queryByLabelText('Preço anunciado')).not.toBeInTheDocument()
  const goal = screen.getByRole('textbox', { name: 'Ganho desejado' })
  await person.type(goal, '7')
  await waitFor(() => expect(requests.at(-1)).toEqual(expect.objectContaining({
    products: [{ product_id: 'product' }], target_gain: { kind: 'fixed', value: '7' }, discounts: ['15'],
  })))
  await waitFor(() => expect(screen.queryByText('Maior desconto mantendo o ganho desejado')).not.toBeInTheDocument())
  expect(screen.queryByText('Maior desconto sem prejuízo')).not.toBeInTheDocument()

  await estimateGain.click()
  expect(screen.getByLabelText('Preço anunciado')).toHaveValue('43,00')
  expect(screen.queryByRole('textbox', { name: 'Ganho desejado' })).not.toBeInTheDocument()
  expect(screen.getByLabelText('Desconto da promoção')).toHaveValue('15')
  await waitFor(() => expect(requests.at(-1)).toEqual(expect.objectContaining({
    products: [{ product_id: 'product', announced_price: '43' }], target_gain: null, discounts: ['15'],
  })))
  expect(await screen.findByText('Maior desconto sem prejuízo')).toBeVisible()
  expect(screen.queryByText('Maior desconto mantendo o ganho desejado')).not.toBeInTheDocument()
})

it('keeps objective switching manual in economy mode until calculate is pressed', async () => {
  const product = { id: 'product', name: 'Camiseta', sku: null, pricing_rule_id: null }
  const requests: Record<string, unknown>[] = []
  fetchMock.mockImplementation(async (path, options) => {
    const url = String(path)
    if (url.endsWith('/marketplace-fee-profiles')) return json([profile])
    if (url.includes('/products?')) return json({ items: [product], total: 1, page: 1, page_size: 10, total_pages: 1, has_next: false, has_previous: false })
    if (url.endsWith('/products/product')) return json(product)
    if (url.endsWith('/catalog-simulation/preview')) {
      requests.push(JSON.parse(String(options?.body)))
      return json({ marketplace_profile_id: 'fee', items: [] })
    }
    return fallback(path)
  })

  const person = userEvent.setup()
  mount(true, '/?aba=personalizada')
  await person.type(screen.getByLabelText('Buscar produto ou SKU'), 'Camiseta')
  await person.click(screen.getByRole('button', { name: 'Buscar' }))
  await person.click(await screen.findByRole('button', { name: 'Camiseta' }))
  await person.click(screen.getByLabelText('Qual preço preciso cobrar para atingir meu ganho'))
  await person.type(screen.getByRole('textbox', { name: 'Ganho desejado' }), '5')
  expect(requests).toHaveLength(0)
  await person.click(screen.getByRole('button', { name: 'Calcular', exact: true }))
  await waitFor(() => expect(requests.at(-1)).toEqual(expect.objectContaining({
    products: [{ product_id: 'product' }], target_gain: { kind: 'fixed', value: '5' },
  })))
})

it('keeps the custom simulation layout while a product selected by URL is loading', async () => {
  const product = { id: 'pending', name: 'Produto carregado', sku: 'P-01', pricing_rule_id: null }
  let finish!: (response: Response) => void
  fetchMock.mockImplementation(async (path) => {
    if (String(path).includes('/products/')) return new Promise<Response>(resolve => { finish = resolve })
    if (String(path).endsWith('/catalog-simulation/preview')) return json({ marketplace_profile_id: null, items: [] })
    return fallback(path)
  })

  mount(false, '/?aba=personalizada&produto=pending')
  const result = await screen.findByRole('region', { name: 'Resultado da simulação' })
  expect(screen.getByRole('heading', { name: 'Parâmetros da simulação' })).toBeInTheDocument()
  expect(within(result).getByText('Preço mínimo para anunciar')).toBeInTheDocument()
  expect(screen.queryByLabelText('Buscar produto ou SKU')).not.toBeInTheDocument()
  expect(screen.getAllByText('—').length).toBeGreaterThan(0)
  await waitFor(() => expect(finish).toBeTypeOf('function'))

  await act(async () => finish(json(product)))
  expect(await screen.findByRole('heading', { name: 'Produto carregado' })).toBeInTheDocument()
  expect(screen.getByRole('region', { name: 'Resultado da simulação' })).toBeInTheDocument()
})

it('keeps personalized results mounted and marks them stale while recalculating or editing invalid values', async () => {
  const product = { id: 'product', name: 'Camiseta', sku: 'CAM-01', pricing_rule_id: null }
  const pending: Array<(response: Response) => void> = []
  let previews = 0
  const response = (gain: string) => json({
    marketplace_profile_id: 'fee',
    items: [{
      reason: null, costs: { total_cost: '10.00' }, reference_price: '20.00', announced_price_used: '20.00',
      pricing_rule_id: null,
      scenarios: [{ discount_percent: '25', effective_price: '15.00', commission: '0.00', fixed_fee: '0.00',
        mandatory_percent_fee: '0.00', mandatory_fixed_fee: '0.00', total_fees: '0.00', estimated_gain: gain,
        estimated_receipt: '15.00', gain_after_all_conditional_expenses: gain, conditional_expenses: [],
        conditional_scenarios: [], meets_target: null }],
      recommendation: { announced_price: '20.00', target_gain: '0.00' }, discount_limits: null,
    }],
  })
  fetchMock.mockImplementation(async (path, options) => {
    const url = String(path)
    if (url.endsWith('/marketplace-fee-profiles')) return json([profile])
    if (url.includes('/products?')) return json({ items: [product], total: 1, page: 1, page_size: 10, total_pages: 1, has_next: false, has_previous: false })
    if (url.endsWith('/products/product')) return json(product)
    if (url.endsWith('/catalog-simulation/preview')) {
      const body = JSON.parse(String(options?.body))
      previews += 1
      if (previews === 1) return response('3.00')
      expect(body.discounts).toEqual(['30'])
      return new Promise<Response>(resolve => pending.push(resolve))
    }
    return fallback(path)
  })

  const person = userEvent.setup()
  mount(false, '/?aba=personalizada')
  await person.click(await screen.findByRole('button', { name: /Camiseta.*CAM-01/ }))
  const panel = await screen.findByRole('region', { name: 'Resultado da simulação' })
  await waitFor(() => expect(within(panel).getByText('R$ 3,00')).toBeVisible())
  const discount = screen.getByLabelText('Desconto da promoção')
  await person.clear(discount)
  await person.type(discount, '30')
  await waitFor(() => expect(pending).toHaveLength(1), { timeout: 1500 })
  expect(screen.getByRole('region', { name: 'Resultado da simulação' })).toBe(panel)
  expect(panel).toHaveAttribute('aria-busy', 'true')
  expect(within(panel).getByRole('status')).toHaveTextContent(/atualizando resultado/i)
  expect(within(panel).getByRole('status').querySelector('svg')).toBeInTheDocument()
  expect(within(panel).getByText('R$ 3,00')).toBeVisible()
  expect(discount).toHaveFocus()

  await act(async () => pending[0](response('4.00')))
  await waitFor(() => expect(panel).toHaveAttribute('aria-busy', 'false'))
  expect(within(panel).getByText('R$ 4,00')).toBeVisible()
  expect(within(panel).getByRole('status')).toHaveTextContent('Resultado atualizado.')
  expect(within(panel).queryByText(/resultado anterior/i)).not.toBeInTheDocument()

  await person.clear(discount)
  expect(screen.getByRole('region', { name: 'Resultado da simulação' })).toBe(panel)
  expect(panel).toHaveAttribute('aria-busy', 'false')
  expect(within(panel).getByRole('status')).toHaveTextContent(/incompletos/i)
  expect(within(panel).getByText('R$ 4,00')).toBeVisible()
  expect(discount).toHaveFocus()
})

it('hides product expansion for single-product groups', async () => {
  fetchMock.mockImplementation(async (path) => {
    const url = String(path)
    if (url.endsWith('/operational/pricing/groups')) return groupPage('25', 1)
    return fallback(path)
  })
  mount(false)
  expect(await screen.findByText('1 produto vinculado')).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Ver produtos' })).not.toBeInTheDocument()
})

it('loads multiple-product members on demand', async () => {
  const memberRequest = vi.fn()
  fetchMock.mockImplementation(async (path) => {
    const url = String(path)
    if (url.endsWith('/operational/pricing/groups')) return groupPage('25', 12)
    if (url.includes('/operational/pricing/groups/group/members?')) {
      memberRequest(url)
      return json({ items: [{ id: 'member', name: 'Produto vinculado', sku: 'SKU-1', pricing_rule_id: 'rule' }],
        total: 1, page: 1, page_size: 20, total_pages: 1, has_next: false, has_previous: false })
    }
    return fallback(path)
  })
  mount(false)
  expect(await screen.findByText('12 produtos vinculados')).toBeVisible()
  expect(memberRequest).not.toHaveBeenCalled()
  await userEvent.click(screen.getByRole('button', { name: 'Ver produtos' }))
  expect(await screen.findByText('Produto vinculado')).toBeVisible()
  expect(memberRequest).toHaveBeenCalledOnce()
})

it('truncates discount limits and displays up to six backend-provided cost decimals', async () => {
  fetchMock.mockImplementation(async (path) => {
    const url = String(path)
    if (url.endsWith('/operational/pricing/groups')) return groupPage('25')
    if (url.endsWith('/groups/group/preview')) return groupPreview('16.212805309734')
    return fallback(path)
  })
  mount(false)
  await userEvent.click(await screen.findByRole('button', { name: 'Camiseta' }))
  expect(await screen.findByText('34,12%')).toBeVisible()
  expect(screen.getByText('31,87%')).toBeVisible()
  expect(screen.queryByText('34,13%')).not.toBeInTheDocument()

  await userEvent.click(screen.getByText(/Entender o cálculo/))
  expect(await screen.findByText('R$ 16,21')).toBeVisible()
  expect(screen.getByText('Custo do produto', { selector: 'dt' })).toBeVisible()
  expect(screen.getByText('Os valores exibidos são arredondados para facilitar a leitura. Os cálculos utilizam a precisão original dos custos.')).toBeVisible()
  expect(screen.getByText('Recebimento após comissão e taxas obrigatórias')).toBeVisible()
  expect(screen.getByText('O recebimento após comissão e taxas obrigatórias não desconta o custo do produto nem as despesas adicionais.')).toBeVisible()
  expect(screen.queryByText(/16,212805309734/)).not.toBeInTheDocument()
})

it('rounds displayed scenario percentages to two decimals and keeps maximum discounts conservative', async () => {
  fetchMock.mockImplementation(async (path) => {
    const url = String(path)
    if (url.endsWith('/operational/pricing/groups')) return groupPage('25')
    if (url.endsWith('/groups/group/preview')) return groupPreview('16.21', '25.126')
    return fallback(path)
  })
  mount(false)
  await userEvent.click(await screen.findByRole('button', { name: 'Camiseta' }))
  expect(await screen.findByText('25,13%')).toBeVisible()
  expect(screen.queryByText('25,126%')).not.toBeInTheDocument()
  expect(screen.getByText('34,12%')).toBeVisible()
  expect(screen.queryByText('34,13%')).not.toBeInTheDocument()
})

it('reports when the backend contract returns only cents instead of extended cost precision', async () => {
  fetchMock.mockImplementation(async (path) => {
    const url = String(path)
    if (url.endsWith('/operational/pricing/groups')) return groupPage('25')
    if (url.endsWith('/groups/group/preview')) return groupPreview('16.21')
    return fallback(path)
  })
  mount(false)
  await userEvent.click(await screen.findByRole('button', { name: 'Camiseta' }))
  await userEvent.click(await screen.findByText(/Entender o cálculo/))
  expect(await screen.findByText('Custo do produto', { selector: 'dt' })).toBeVisible()
  expect(screen.queryByText(/backend|API|contrato/i)).not.toBeInTheDocument()
  expect(screen.queryByText('Os valores exibidos são arredondados para facilitar a leitura. Os cálculos utilizam a precisão original dos custos.')).not.toBeInTheDocument()
})

it('lets mouse and keyboard select table rows without changing applied discount or expenses', async () => {
  fetchMock.mockImplementation(async (path) => {
    const url = String(path)
    if (url.endsWith('/operational/pricing/groups')) return groupPage('25')
    if (url.endsWith('/groups/group/preview')) return groupPreview('16.21')
    return fallback(path)
  })
  const person = userEvent.setup()
  mount(false)
  await person.click(await screen.findByRole('button', { name: 'Camiseta' }))

  const appliedDiscount = await screen.findByRole('row', { name: /25%.*Aplicado/ })
  const otherDiscount = screen.getByRole('row', { name: /30%/ })
  expect(appliedDiscount).toHaveClass('op-applied-row')
  await person.click(otherDiscount)
  expect(otherDiscount).toHaveAttribute('aria-selected', 'true')
  expect(otherDiscount).not.toHaveClass('op-applied-row')
  expect(appliedDiscount).toHaveClass('op-applied-row')
  expect(screen.getByLabelText('Desconto global')).toHaveValue('25')

  await person.click(screen.getByRole('button', { name: 'Comparar despesas' }))
  const normalRow = await screen.findByRole('row', { name: /Venda normal/ })
  const expenseRow = screen.getByRole('row', { name: /Com Live/ })
  expenseRow.focus()
  await person.keyboard('{Enter}')
  expect(expenseRow).toHaveAttribute('aria-selected', 'true')
  expect(expenseRow).not.toHaveClass('op-applied-row')
  expect(normalRow).toHaveClass('op-applied-row')
  expect(screen.getByLabelText('Desconto global')).toHaveValue('25')
  await person.click(screen.getByText('Despesas'))
  expect(screen.getByRole('checkbox', { name: /Live/ })).not.toBeChecked()
})

it('shows backend unavailability reasons instead of replacing them with a generic message', async () => {
  fetchMock.mockImplementation(async (path) => {
    const url = String(path)
    if (url.endsWith('/operational/pricing/groups')) return groupPage('25')
    if (url.endsWith('/groups/group/preview')) return json({
      marketplace_profile_id: 'fee',
      items: [{ reason: 'A meta comercial não pode ser atingida.', costs: { total_cost: '10' },
        reference_price: null, announced_price_used: null, pricing_rule_id: 'rule', scenarios: [],
        recommendation: null, discount_limits: null }],
    })
    return fallback(path)
  })
  mount(false)
  await userEvent.click(await screen.findByRole('button', { name: 'Camiseta' }))
  expect(await screen.findByText('A meta comercial não pode ser atingida.')).toBeVisible()
  expect(screen.queryByText(/Não foi possível calcular o preço com os dados atuais/)).not.toBeInTheDocument()
})
