import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { RuleDrawer } from './RuleEditor'
import type { Rule } from '../pages/trading/types'

const { api } = vi.hoisted(() => ({ api: vi.fn() }))
vi.mock('../auth/AuthProvider', () => ({
  useAuth: () => ({ api, identity: { company: { currency: 'BRL' } } }),
}))

const savedRule: Rule = {
  id: 'rule-1',
  name: 'Margem por perfil',
  description: null,
  is_default: false,
  version: 1,
  archived_at: null,
  strategy_key: 'margin_fees',
  parameters: { fee_source: 'profile', margin: '22.5', rounding: 'ending_99' },
}

beforeEach(() => {
  if (!HTMLDialogElement.prototype.showModal) {
    Object.defineProperties(HTMLDialogElement.prototype, {
      showModal: { value(this: HTMLDialogElement) { this.setAttribute('open', '') }, configurable: true },
      close: { value(this: HTMLDialogElement) { this.removeAttribute('open') }, configurable: true },
    })
  }
})

afterEach(() => api.mockReset())

it('cria regra com taxas de perfil sem enviar campos manuais', async () => {
  api.mockResolvedValue(savedRule)
  const person = userEvent.setup()
  render(<RuleDrawer adding onClose={vi.fn()} onSaved={vi.fn()} />)

  await person.type(screen.getByLabelText('Nome da regra'), 'Margem por perfil')
  await person.selectOptions(screen.getByLabelText('Como calcular o preço'), 'margin_fees')
  await person.clear(screen.getByLabelText('Margem (%)'))
  await person.type(screen.getByLabelText('Margem (%)'), '22,5')
  await person.selectOptions(screen.getByLabelText('Origem das taxas'), 'profile')
  expect(screen.queryByLabelText('Taxas/comissões (%)')).not.toBeInTheDocument()
  expect(screen.queryByLabelText('Custo adicional fixo')).not.toBeInTheDocument()
  await person.selectOptions(screen.getByLabelText('Arredondamento do preço anunciado'), 'ending_99')
  await person.click(screen.getByRole('button', { name: 'Salvar e selecionar' }))

  expect(api).toHaveBeenCalledWith('/pricing-rules', expect.objectContaining({
    method: 'POST',
    body: JSON.stringify({
      name: 'Margem por perfil',
      description: null,
      is_default: false,
      strategy_key: 'margin_fees',
      parameters: { fee_source: 'profile', margin: '22.5', rounding: 'ending_99' },
    }),
  }))
})

it('salva diretamente a edição quando a regra não afeta produtos ativos', async () => {
  api.mockImplementation(async (path: string) => path.startsWith('/dependencies/impact/')
    ? { entity_type: 'pricing_rule', entity_id: 'rule-1', total: 0, items: [], revision: 'a'.repeat(64) }
    : { ...savedRule, parameters: { fee_source: 'manual', margin: '22.5', fees: '0', fixed_cost: '0', rounding: 'ending_99' } })
  const person = userEvent.setup()
  render(<RuleDrawer item={savedRule} onClose={vi.fn()} onSaved={vi.fn()} />)

  expect(screen.getByLabelText('Origem das taxas')).toHaveValue('profile')
  expect(screen.getByLabelText('Margem (%)')).toHaveValue('22,5')
  expect(screen.getByLabelText('Arredondamento do preço anunciado')).toHaveValue('ending_99')
  await person.selectOptions(screen.getByLabelText('Origem das taxas'), 'manual')
  expect(screen.getByLabelText('Taxas/comissões (%)')).toHaveValue('0')
  expect(screen.getByLabelText('Custo adicional fixo')).toHaveValue('0,00')
  await person.clear(screen.getByLabelText('Taxas/comissões (%)'))
  await person.type(screen.getByLabelText('Taxas/comissões (%)'), '10')
  await person.click(screen.getByRole('button', { name: 'Salvar alterações' }))
  await waitFor(() => expect(api).toHaveBeenCalledWith('/pricing-rules/rule-1', expect.objectContaining({
    method: 'PATCH', body: expect.stringContaining('expected_impact_revision'),
  })))

  expect(api).toHaveBeenCalledWith('/pricing-rules/rule-1', expect.objectContaining({
    method: 'PATCH',
    body: JSON.stringify({
      name: 'Margem por perfil',
      description: null,
      is_default: false,
      strategy_key: 'margin_fees',
      parameters: { fee_source: 'manual', margin: '22.5', fees: '10', fixed_cost: '0', rounding: 'ending_99' },
      expected_version: 1,
      expected_impact_revision: 'a'.repeat(64),
    }),
  }))
})

it('apresenta nomes, explicações, exemplos e arredondamento sem termos técnicos', async () => {
  const person = userEvent.setup()
  render(<RuleDrawer adding onClose={vi.fn()} onSaved={vi.fn()} />)

  const strategy = screen.getByLabelText('Como calcular o preço')
  expect(strategy).toHaveDisplayValue('Acréscimo sobre custo produtivo')
  expect(screen.getByText(/custo produtivo do produto/)).toBeVisible()
  expect(screen.getByText(/o preço antes do arredondamento é R\$ 130/)).toBeVisible()
  expect(screen.queryByText(/markup/i)).not.toBeInTheDocument()

  await person.selectOptions(strategy, 'markup_fees')
  expect(strategy).toHaveDisplayValue('Acréscimo sobre custo total')
  expect(screen.getByLabelText('Acréscimo sobre custo total (%)')).toBeVisible()
  expect(screen.getAllByText(/taxas obrigatórias do perfil/i).length).toBeGreaterThan(0)
  expect(screen.queryByText(/markup/i)).not.toBeInTheDocument()

  await person.selectOptions(screen.getByLabelText('Arredondamento do preço anunciado'), 'ending_90')
  expect(screen.getByLabelText('Arredondamento do preço anunciado')).toHaveDisplayValue('Terminação mínima ,90')
  expect(screen.getByText(/não ficar abaixo do mínimo calculado/i)).toBeVisible()
})

it('configura a meta persistente de ganho fixo por unidade, inclusive zero', async () => {
  api.mockResolvedValue({ ...savedRule, strategy_key: 'fixed_gain', parameters: { gain: '0', rounding: 'none' } })
  const person = userEvent.setup()
  render(<RuleDrawer adding onClose={vi.fn()} onSaved={vi.fn()} />)
  await person.type(screen.getByLabelText('Nome da regra'), 'Ganho de dois e cinquenta')
  const strategy = screen.getByLabelText('Como calcular o preço')
  await person.selectOptions(strategy, 'fixed_gain')
  expect(strategy).toHaveDisplayValue('Ganho fixo por unidade')
  expect(screen.getByLabelText('Quanto deseja ganhar por unidade? (R$)')).toHaveValue('0,00')
  expect(screen.getByText(/custo do produto.*taxas obrigatórias.*ganho/i)).toBeVisible()
  expect(screen.getByText(/R\$ 12,00.*R\$ 20,56/)).toBeVisible()
  await person.click(screen.getByRole('button', { name: 'Salvar e selecionar' }))
  expect(api).toHaveBeenCalledWith('/pricing-rules', expect.objectContaining({
    method: 'POST',
    body: expect.stringContaining('"strategy_key":"fixed_gain","parameters":{"gain":"0","rounding":"none"}'),
  }))
})
