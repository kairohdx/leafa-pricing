import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { NewRulePage, RuleDetailPage } from './Rules'

const { api } = vi.hoisted(() => ({ api: vi.fn() }))
vi.mock('../../auth/AuthProvider', () => ({
  useAuth: () => ({
    api,
    identity: { company: { currency: 'BRL' }, user: { role: 'admin' } },
  }),
}))

afterEach(() => api.mockReset())

it('cria uma regra administrativa com parâmetros canônicos e sem taxas manuais no modo perfil', async () => {
  api.mockImplementation((path: string) => {
    if (path === '/pricing-rules/preview') {
      return Promise.resolve({
        status: 'unavailable',
        reason: 'Perfil comercial indisponível.',
        base_cost: '100',
        price_before_adjustment: null,
        suggested_price: null,
        adjustment: null,
        details: {},
      })
    }
    return Promise.resolve({
      id: 'rule-1',
      name: 'Margem por perfil',
      description: null,
      is_default: false,
      version: 1,
      archived_at: null,
      strategy_key: 'margin_fees',
      parameters: { fee_source: 'profile', margin: '20', rounding: 'ending_90' },
    })
  })

  const person = userEvent.setup()
  render(<MemoryRouter initialEntries={['/precificacao/nova']}><Routes>
    <Route path="/precificacao/nova" element={<NewRulePage />} />
  </Routes></MemoryRouter>)

  await person.type(screen.getByLabelText('Nome da regra'), 'Margem por perfil')
  await person.click(screen.getByRole('button', { name: /Margem \+ taxas/ }))
  await person.selectOptions(screen.getByLabelText('Origem das taxas'), 'profile')
  await person.clear(screen.getByLabelText('Margem (%)'))
  await person.type(screen.getByLabelText('Margem (%)'), '20')
  await person.selectOptions(screen.getByLabelText('Arredondamento comercial'), 'ending_90')
  await person.click(screen.getByRole('button', { name: 'Salvar regra' }))

  await waitFor(() => expect(api).toHaveBeenCalledWith('/pricing-rules', expect.objectContaining({
    method: 'POST',
    body: JSON.stringify({
      name: 'Margem por perfil',
      description: null,
      is_default: false,
      strategy_key: 'margin_fees',
      parameters: { fee_source: 'profile', margin: '20', rounding: 'ending_90' },
    }),
  })))
})

it('abre edição administrativa com valores do backend e envia o formato canônico ao trocar a origem', async () => {
  const existingRule = {
    id: 'rule-2',
    name: 'Margem histórica',
    description: 'Regra existente',
    is_default: false,
    version: 3,
    archived_at: null,
    strategy_key: 'margin_fees',
    parameters: { fee_source: 'profile', margin: '22.5', rounding: 'ending_99' },
  } satisfies import('./types').Rule
  api.mockImplementation((path: string, options?: RequestInit) => {
    if (path === '/pricing-rules/preview') {
      return Promise.resolve({
        status: 'unavailable',
        reason: 'Perfil comercial indisponível.',
        base_cost: '100',
        price_before_adjustment: null,
        suggested_price: null,
        adjustment: null,
        details: {},
      })
    }
    if (options?.method === 'PATCH') return Promise.resolve({
      ...existingRule,
      parameters: { fee_source: 'manual', margin: '22.5', fees: '8', fixed_cost: '0', rounding: 'ending_99' },
    })
    return Promise.resolve(existingRule)
  })

  const person = userEvent.setup()
  render(<MemoryRouter initialEntries={['/precificacao/rule-2']}><Routes>
    <Route path="/precificacao/:id" element={<RuleDetailPage />} />
  </Routes></MemoryRouter>)

  await person.click(await screen.findByRole('button', { name: 'Editar regra' }))
  expect(screen.getByLabelText('Margem (%)')).toHaveValue('22,5')
  expect(screen.getByLabelText('Arredondamento comercial')).toHaveValue('ending_99')
  await person.selectOptions(screen.getByLabelText('Origem das taxas'), 'manual')
  await person.clear(screen.getByLabelText('Taxas/comissões (%)'))
  await person.type(screen.getByLabelText('Taxas/comissões (%)'), '8')
  await person.click(screen.getByRole('button', { name: 'Salvar regra' }))

  await waitFor(() => expect(api).toHaveBeenCalledWith('/pricing-rules/rule-2', expect.objectContaining({
    method: 'PATCH',
    body: JSON.stringify({
      expected_version: 3,
      strategy_key: 'margin_fees',
      parameters: { fee_source: 'manual', margin: '22.5', fees: '8', fixed_cost: '0', rounding: 'ending_99' },
    }),
  })))
})
