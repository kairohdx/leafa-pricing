import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { beforeEach, expect, it, vi } from 'vitest'
import { createRuleConfiguration, RuleSimulator, StrategyFields } from './PricingCalculator'
import type { RuleConfiguration } from './types'

const api = vi.fn()
const session = vi.hoisted(() => ({ company: { id: 'c', currency: 'BRL' }, user: { id: 'u' } }))
vi.mock('../../auth/AuthProvider', () => ({ useAuth: () => ({ api, identity: session }) }))
const calculation = { status: 'available', base_cost: '100', price_before_adjustment: '130', suggested_price: '130.90', adjustment: '0.90', details: { fees_amount: '0', resulting_margin_percent: '23.6' } }
beforeEach(() => { session.company.id = 'c'; api.mockReset().mockResolvedValue(calculation) })

function ConfigurationEditor({ initial }: { initial: RuleConfiguration }) {
  const [configuration, setConfiguration] = useState(initial)
  return <>
    <StrategyFields value={configuration} onChange={setConfiguration} />
    <output data-testid="configuration">{JSON.stringify(configuration)}</output>
  </>
}

it('envia decimais ao backend e exibe o resultado retornado pelo motor', async () => {
  render(<RuleSimulator configuration={createRuleConfiguration('markup_percent', '30')} />)
  expect(await screen.findByText('R$ 130,90', { selector: '.metric-value' })).toBeInTheDocument()
  expect(JSON.parse(api.mock.calls[0][1].body)).toEqual({ strategy_key: 'markup_percent', parameters: { percentage: '30', rounding: 'none' }, base_cost: '100' })
  await userEvent.clear(screen.getByLabelText('Custo para testar'))
  await userEvent.type(screen.getByLabelText('Custo para testar'), '0,15')
  await waitFor(() => expect(JSON.parse(api.mock.calls.at(-1)![1].body).base_cost).toBe('0.15'))
})

it('oferece as sete estratégias e troca entre origem manual e perfil sem conservar taxas manuais', async () => {
  render(<ConfigurationEditor initial={{
    strategy_key: 'margin_fees',
    parameters: { fee_source: 'manual', margin: '20', fees: '15', fixed_cost: '3', rounding: 'ending_99' },
  }} />)
  expect(screen.getAllByRole('button')).toHaveLength(7)
  expect(screen.getByLabelText('Taxas/comissões (%)')).toBeInTheDocument()
  await userEvent.selectOptions(screen.getByLabelText('Origem das taxas'), 'profile')
  expect(screen.queryByLabelText('Taxas/comissões (%)')).not.toBeInTheDocument()
  expect(screen.queryByLabelText('Custo adicional fixo')).not.toBeInTheDocument()
  expect(JSON.parse(screen.getByTestId('configuration').textContent || '')).toEqual({
    strategy_key: 'margin_fees',
    parameters: { fee_source: 'profile', margin: '20', rounding: 'ending_99' },
  })
  await userEvent.selectOptions(screen.getByLabelText('Origem das taxas'), 'manual')
  expect(JSON.parse(screen.getByTestId('configuration').textContent || '')).toEqual({
    strategy_key: 'margin_fees',
    parameters: { fee_source: 'manual', margin: '20', fees: '0', fixed_cost: '0', rounding: 'ending_99' },
  })
  await userEvent.click(screen.getByRole('button', { name: /Markup com taxas comerciais/ }))
  expect(screen.getByLabelText('Markup sobre custo (%)')).toBeInTheDocument()
  expect(screen.getByText(/perfil comercial da empresa.*taxas obrigatórias/i)).toBeInTheDocument()
  expect(JSON.parse(screen.getByTestId('configuration').textContent || '')).toEqual({
    strategy_key: 'markup_fees',
    parameters: { percentage: '0', rounding: 'none' },
  })
})

it('configura ganho fixo por unidade e o envia ao motor sem calcular preço no frontend', async () => {
  render(<ConfigurationEditor initial={createRuleConfiguration('markup_percent')} />)
  await userEvent.click(screen.getByRole('button', { name: /Ganho fixo por unidade/ }))
  expect(screen.getByLabelText('Quanto deseja ganhar por unidade? (R$)')).toHaveValue('0,00')
  await userEvent.clear(screen.getByLabelText('Quanto deseja ganhar por unidade? (R$)'))
  await userEvent.type(screen.getByLabelText('Quanto deseja ganhar por unidade? (R$)'), '2,50')
  expect(JSON.parse(screen.getByTestId('configuration').textContent || '')).toEqual({
    strategy_key: 'fixed_gain', parameters: { gain: '2.50', rounding: 'none' },
  })
  render(<RuleSimulator configuration={{
    strategy_key: 'fixed_gain', parameters: { gain: '2.50', rounding: 'ending_90' },
  }} />)
  await waitFor(() => expect(api).toHaveBeenCalled())
  expect(JSON.parse(api.mock.calls.at(-1)![1].body)).toEqual({
    strategy_key: 'fixed_gain', parameters: { gain: '2.50', rounding: 'ending_90' }, base_cost: '100',
  })
})

it('não transforma cálculo indisponível em zero', async () => {
  api.mockResolvedValue({ status: 'unavailable', reason: 'Sem custo.', base_cost: null, price_before_adjustment: null, suggested_price: null, adjustment: null, details: {} })
  render(<RuleSimulator configuration={createRuleConfiguration('markup_percent', '30')} />)
  expect(await screen.findByText('Sem custo.')).toBeInTheDocument()
  expect(screen.queryByText('R$ 0')).not.toBeInTheDocument()
  expect(screen.getAllByText('Indisponível').length).toBeGreaterThan(0)
})

it('descarta respostas atrasadas de parâmetros anteriores', async () => {
  let resolveOld: (value: unknown) => void = () => {}
  api.mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve })).mockResolvedValue(calculation)
  const view = render(<RuleSimulator configuration={createRuleConfiguration('markup_percent', '10')} />)
  await waitFor(() => expect(api).toHaveBeenCalledTimes(1))
  view.rerender(<RuleSimulator configuration={createRuleConfiguration('markup_percent', '30')} />)
  expect(await screen.findByText('R$ 130,90', { selector: '.metric-value' })).toBeInTheDocument()
  resolveOld({ ...calculation, suggested_price: '110' })
  await waitFor(() => expect(screen.queryByText('R$ 110')).not.toBeInTheDocument())
})

it('mantém resposta anterior durante recálculo e a descarta ao trocar empresa', async () => {
  const view = render(<RuleSimulator configuration={createRuleConfiguration('markup_percent', '30')} />)
  expect(await screen.findByText('R$ 130,90', { selector: '.metric-value' })).toBeInTheDocument()
  api.mockImplementation(() => new Promise(() => {}))
  view.rerender(<RuleSimulator configuration={createRuleConfiguration('markup_percent', '40')} />)
  expect(screen.getByText('Atualizando… Resultado anterior.')).toBeInTheDocument()
  expect(screen.getByText('R$ 130,90', { selector: '.metric-value' })).toBeInTheDocument()
  session.company.id = 'another-company'
  view.rerender(<RuleSimulator configuration={createRuleConfiguration('markup_percent', '40')} />)
  expect(screen.queryByText('R$ 130,90', { selector: '.metric-value' })).not.toBeInTheDocument()
})

it('clicar na estratégia atual não altera parâmetros', async () => {
  const change = vi.fn()
  render(<StrategyFields value={createRuleConfiguration('markup_percent', '37.5')} onChange={change} />)
  await userEvent.click(screen.getByRole('button', { name: /Acréscimo sobre custo/ }))
  expect(change).not.toHaveBeenCalled()
})

it('serializa o perfil comercial sem parâmetros manuais na pré-visualização', async () => {
  render(<RuleSimulator configuration={{
    strategy_key: 'margin_fees',
    parameters: { fee_source: 'profile', margin: '22.5', rounding: 'ending_90' },
  }} />)
  await waitFor(() => expect(api).toHaveBeenCalledTimes(1))
  expect(JSON.parse(api.mock.calls[0][1].body)).toEqual({
    strategy_key: 'margin_fees',
    parameters: { fee_source: 'profile', margin: '22.5', rounding: 'ending_90' },
    base_cost: '100',
  })
})
