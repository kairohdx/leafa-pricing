import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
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

function groupPage(discount: string) {
  return json({
    items: [{ group_id: 'group', product_id: 'product', product_name: 'Camiseta', product_count: 12, total_cost: '10',
      reference_price: '20', estimated_gain: discount === '90' ? '-8.00' : '5.00', pricing_rule_id: 'rule' }],
    total: 1, total_products: 12, page: 1, page_size: 20, total_pages: 1, marketplace_profile_id: 'fee',
  })
}

function mount(economy: boolean) {
  render(<MemoryRouter><AuthProvider><PreferencesContext.Provider value={{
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
  fireEvent.change(screen.getByLabelText('Desconto da promoção'), { target: { value: '90' } })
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
  const input = screen.getByLabelText('Desconto da promoção')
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
