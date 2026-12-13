import { MoneyField } from '../../components/ValueFields'
import { decimalText, moneyText } from '../catalog/decimals'
import { useEffect, useRef, useState } from 'react'
import { useAuth } from '../../auth/AuthProvider'
import { Field, SelectField } from '../../components/Forms'
import { errorMessage } from '../../api/client'
import type { RoundingPolicy, RuleConfiguration, StrategyKey } from './types'

export const strategies = {
  markup_percent: { name: 'Acréscimo sobre custo', description: 'Adicione uma porcentagem ao custo. R$ 100 + 30% → R$ 130.' },
  target_margin: { name: 'Margem desejada', description: 'Defina a margem desejada sobre o preço de venda.' },
  margin_fees: { name: 'Margem + taxas', description: 'Defina a margem e escolha taxas manuais ou o perfil comercial da empresa.' },
  markup_fees: { name: 'Markup com taxas comerciais', description: 'Adicione um percentual ao custo total. As taxas obrigatórias do perfil comercial são incluídas automaticamente.' },
  cost_multiplier: { name: 'Multiplicar o custo', description: 'Ex.: vender por 2,5 vezes o custo.' },
  fixed_addition: { name: 'Acréscimo fixo', description: 'Adicione sempre o mesmo valor ao custo.' },
  fixed_gain: { name: 'Ganho fixo por unidade', description: 'Informe quanto deseja ganhar por unidade. O preço considera o custo do produto e as taxas obrigatórias do perfil comercial.' },
} satisfies Record<StrategyKey, { name: string; description: string }>

export function isStrategyKey(key: string): key is StrategyKey {
  return Object.hasOwn(strategies, key)
}

export function isRoundingPolicy(value: string): value is RoundingPolicy {
  return value === 'none' || value === 'integer' || value === 'ending_90' || value === 'ending_99'
}

function isFeeSource(value: string): value is 'manual' | 'profile' {
  return value === 'manual' || value === 'profile'
}

export function strategyName(key: string) {
  return isStrategyKey(key) ? strategies[key].name : 'Configuração antiga — escolha uma estratégia para calcular'
}

export type ParameterKey = 'percentage' | 'margin' | 'fees' | 'fixed_cost' | 'multiplier' | 'addition' | 'gain'
export type ParameterField = { key: ParameterKey; label: string; kind: 'percentage' | 'money' | 'number'; value: string }

export function createRuleConfiguration(strategy_key: StrategyKey, markup = '0'): RuleConfiguration {
  switch (strategy_key) {
    case 'markup_percent':
      return { strategy_key, parameters: { percentage: markup, rounding: 'none' } }
    case 'target_margin':
      return { strategy_key, parameters: { margin: '0', rounding: 'none' } }
    case 'margin_fees':
      return { strategy_key, parameters: { fee_source: 'manual', margin: '0', fees: '0', fixed_cost: '0', rounding: 'none' } }
    case 'markup_fees':
      return { strategy_key, parameters: { percentage: '0', rounding: 'none' } }
    case 'cost_multiplier':
      return { strategy_key, parameters: { multiplier: '1', rounding: 'none' } }
    case 'fixed_addition':
      return { strategy_key, parameters: { addition: '0', rounding: 'none' } }
    case 'fixed_gain':
      return { strategy_key, parameters: { gain: '0', rounding: 'none' } }
  }
}

export function changeFeeSource(configuration: RuleConfiguration, fee_source: 'manual' | 'profile'): RuleConfiguration {
  if (configuration.strategy_key !== 'margin_fees') return configuration
  if (configuration.parameters.fee_source === 'manual') {
    if (fee_source === 'manual') return configuration
    const { margin, rounding } = configuration.parameters
    return { strategy_key: 'margin_fees', parameters: { fee_source: 'profile', margin, rounding } }
  }
  if (fee_source === 'profile') return configuration
  const { margin, rounding } = configuration.parameters
  return { strategy_key: 'margin_fees', parameters: { fee_source: 'manual', margin, fees: '0', fixed_cost: '0', rounding } }
}

export function configurationFields(configuration: RuleConfiguration): ParameterField[] {
  switch (configuration.strategy_key) {
    case 'markup_percent':
      return [{ key: 'percentage', label: 'Acréscimo (%)', kind: 'percentage', value: configuration.parameters.percentage }]
    case 'target_margin':
      return [{ key: 'margin', label: 'Margem (%)', kind: 'percentage', value: configuration.parameters.margin }]
    case 'margin_fees':
      return configuration.parameters.fee_source === 'manual'
        ? [
            { key: 'margin', label: 'Margem (%)', kind: 'percentage', value: configuration.parameters.margin },
            { key: 'fees', label: 'Taxas/comissões (%)', kind: 'percentage', value: configuration.parameters.fees },
            { key: 'fixed_cost', label: 'Custo adicional fixo', kind: 'money', value: configuration.parameters.fixed_cost },
          ]
        : [{ key: 'margin', label: 'Margem (%)', kind: 'percentage', value: configuration.parameters.margin }]
    case 'markup_fees':
      return [{ key: 'percentage', label: 'Markup sobre custo (%)', kind: 'percentage', value: configuration.parameters.percentage }]
    case 'cost_multiplier':
      return [{ key: 'multiplier', label: 'Multiplicador', kind: 'number', value: configuration.parameters.multiplier }]
    case 'fixed_addition':
      return [{ key: 'addition', label: 'Valor adicional', kind: 'money', value: configuration.parameters.addition }]
    case 'fixed_gain':
      return [{ key: 'gain', label: 'Quanto deseja ganhar por unidade? (R$)', kind: 'money', value: configuration.parameters.gain }]
  }
}

export function updateConfigurationField(configuration: RuleConfiguration, key: ParameterKey, value: string): RuleConfiguration {
  switch (configuration.strategy_key) {
    case 'markup_percent':
      return key === 'percentage' ? { ...configuration, parameters: { ...configuration.parameters, percentage: value } } : configuration
    case 'target_margin':
      return key === 'margin' ? { ...configuration, parameters: { ...configuration.parameters, margin: value } } : configuration
    case 'margin_fees':
      if (configuration.parameters.fee_source === 'profile') {
        return key === 'margin'
          ? { ...configuration, parameters: { ...configuration.parameters, margin: value } }
          : configuration
      }
      if (key === 'margin') return { ...configuration, parameters: { ...configuration.parameters, margin: value } }
      if (key === 'fees') return { ...configuration, parameters: { ...configuration.parameters, fees: value } }
      if (key === 'fixed_cost') return { ...configuration, parameters: { ...configuration.parameters, fixed_cost: value } }
      return configuration
    case 'markup_fees':
      return key === 'percentage' ? { ...configuration, parameters: { ...configuration.parameters, percentage: value } } : configuration
    case 'cost_multiplier':
      return key === 'multiplier' ? { ...configuration, parameters: { ...configuration.parameters, multiplier: value } } : configuration
    case 'fixed_addition':
      return key === 'addition' ? { ...configuration, parameters: { ...configuration.parameters, addition: value } } : configuration
    case 'fixed_gain':
      return key === 'gain' ? { ...configuration, parameters: { ...configuration.parameters, gain: value } } : configuration
  }
}

export function updateConfigurationRounding(configuration: RuleConfiguration, rounding: RoundingPolicy): RuleConfiguration {
  switch (configuration.strategy_key) {
    case 'markup_percent':
      return { ...configuration, parameters: { ...configuration.parameters, rounding } }
    case 'target_margin':
      return { ...configuration, parameters: { ...configuration.parameters, rounding } }
    case 'margin_fees':
      if (configuration.parameters.fee_source === 'profile') {
        return { ...configuration, parameters: { ...configuration.parameters, rounding } }
      }
      return { ...configuration, parameters: { ...configuration.parameters, rounding } }
    case 'markup_fees':
      return { ...configuration, parameters: { ...configuration.parameters, rounding } }
    case 'cost_multiplier':
      return { ...configuration, parameters: { ...configuration.parameters, rounding } }
    case 'fixed_addition':
      return { ...configuration, parameters: { ...configuration.parameters, rounding } }
    case 'fixed_gain':
      return { ...configuration, parameters: { ...configuration.parameters, rounding } }
  }
}

export function configurationRows(configuration: RuleConfiguration) {
  const rows: { label: string; value: string; kind: ParameterField['kind'] | 'text' }[] =
    configurationFields(configuration).map(({ label, value, kind }) => ({ label, value, kind }))
  if (configuration.strategy_key === 'margin_fees') {
    rows.push({ label: 'Origem das taxas', value: configuration.parameters.fee_source === 'profile' ? 'Perfil comercial da empresa' : 'Taxas manuais', kind: 'text' })
  }
  const rounding = {
    none: 'Sem ajuste comercial',
    integer: 'Valor inteiro',
    ending_90: 'Terminar em ,90',
    ending_99: 'Terminar em ,99',
  }[configuration.parameters.rounding]
  rows.push({ label: 'Arredondamento comercial', value: rounding, kind: 'text' })
  return rows
}

function scaled(value: string) {
  const [whole, fraction = ''] = value.split('.')
  return BigInt(whole + fraction.padEnd(12, '0'))
}

export function parameterError(key: ParameterKey, value: string, configuration: RuleConfiguration) {
  if (!/^\d+(?:\.\d{1,12})?$/.test(value)) return 'Informe um número positivo ou zero, com até 12 casas decimais.'
  const amount = scaled(value)
  if (amount > 92233720368547758070000000000000n) return 'O valor excede o limite aceito.'
  if (key === 'multiplier' && amount === 0n) return 'Informe um multiplicador maior que zero.'
  if (configuration.strategy_key === 'margin_fees') {
    if (key === 'margin' && amount >= 100000000000000n) return 'A margem deve ser menor que 100%.'
    if (configuration.parameters.fee_source === 'manual' && (key === 'margin' || key === 'fees')) {
      const other = key === 'margin' ? configuration.parameters.fees : configuration.parameters.margin
      if (/^\d+(?:\.\d{1,12})?$/.test(other) && amount + scaled(other) >= 100000000000000n) {
        return 'A margem somada às taxas deve ser menor que 100%.'
      }
    }
  } else if (configuration.strategy_key === 'target_margin' && amount >= 100000000000000n) {
    return 'A margem deve ser menor que 100%.'
  }
  return undefined
}

export function configurationErrors(configuration: RuleConfiguration) {
  return Object.fromEntries(configurationFields(configuration).flatMap(({ key, value }) => {
    const error = parameterError(key, value, configuration)
    return error ? [[`parameters.${key}`, error]] : []
  }))
}

export type Calculation = {
  status: 'available' | 'unavailable'
  reason: string | null
  base_cost: string | null
  price_before_adjustment: string | null
  suggested_price: string | null
  adjustment: string | null
  details: { fees_amount?: string; resulting_margin_percent?: string | null }
}

export function usePreview<T>(path: string, body: string, enabled = true) {
  const { api, identity } = useAuth()
  const owner = `${identity?.company.id}:${identity?.user.id}:${path}`
  const key = `${owner}:${body}`
  const [state, setState] = useState<{ body: string; owner?: string; data?: T; error?: string }>({ body: '' })
  useEffect(() => {
    if (!enabled) return
    let active = true
    const timer = setTimeout(() => {
      api<T>(path, { method: 'POST', body }).then(data => { if (active) setState({ body: key, owner, data }) }).catch(error => { if (active) setState({ body: key, owner, error: `Não foi possível calcular. ${errorMessage(error)}` }) })
    }, 300)
    return () => { active = false; clearTimeout(timer) }
  }, [api, path, body, key, owner, enabled])
  return { ...(state.owner === owner ? state : { body }), stale: state.body !== key || !enabled }
}

export function StrategyFields({ value, onChange, errors = {} }: { errors?: Record<string, string>; value: RuleConfiguration; onChange: (configuration: RuleConfiguration) => void }) {
  const drafts = useRef<Partial<Record<StrategyKey, RuleConfiguration>>>({})
  const [touched, setTouched] = useState<Record<string, boolean>>({})
  const { identity } = useAuth()
  function choose(key: string) {
    if (!isStrategyKey(key) || key === value.strategy_key) return
    setTouched({})
    drafts.current[value.strategy_key] = value
    const saved = drafts.current[key]
    onChange(saved?.strategy_key === key ? saved : createRuleConfiguration(key))
  }
  const fields = configurationFields(value)
  const update = (key: ParameterKey, next: string) => onChange(updateConfigurationField(value, key, next))
  return <section><h3>Como você quer calcular o preço?</h3>
    <div className="catalog-grid">{Object.entries(strategies).map(([key, option]) => <button type="button" className="catalog-card" aria-pressed={value.strategy_key === key} key={key} onClick={() => choose(key)}><strong>{value.strategy_key === key && <span aria-hidden="true">✓ </span>}{option.name}</strong><p>{option.description}</p></button>)}</div>
    {value.strategy_key === 'margin_fees' && <>
      <SelectField label="Origem das taxas" value={value.parameters.fee_source} onChange={fee_source => {
        if (isFeeSource(fee_source)) onChange(changeFeeSource(value, fee_source))
      }}>
        <option value="manual">Taxas manuais</option><option value="profile">Perfil comercial da empresa</option>
      </SelectField>
      {value.parameters.fee_source === 'profile' && <p className="info-note">As taxas obrigatórias do perfil comercial da empresa serão aplicadas automaticamente.</p>}
    </>}
    {value.strategy_key === 'markup_fees' && <p className="info-note">O perfil comercial da empresa e suas taxas obrigatórias são considerados automaticamente. Não são necessárias taxas manuais.</p>}
    <div className="form-grid">{fields.map(({ key, label, kind, value: fieldValue }) => kind === 'money'
      ? <MoneyField key={key} label={label} currency={identity?.company.currency || 'BRL'} value={fieldValue} onChange={next => update(key, next)} />
      : <Field key={key} label={label} error={errors[`parameters.${key}`] || (touched[key] ? parameterError(key, fieldValue, value) : undefined)} onBlur={() => setTouched({ ...touched, [key]: true })} required inputMode="decimal" value={fieldValue.replace('.', ',')} onChange={event => update(key, event.target.value.replace(',', '.'))} />)}</div>
    <SelectField label="Arredondamento comercial" value={value.parameters.rounding} onChange={rounding => {
      if (isRoundingPolicy(rounding)) onChange(updateConfigurationRounding(value, rounding))
    }}>
      <option value="none">Sem ajuste comercial</option><option value="integer">Para cima, valor inteiro</option><option value="ending_90">Terminar em ,90</option><option value="ending_99">Terminar em ,99</option>
    </SelectField>
  </section>
}

export function RuleSimulator({ configuration }: { configuration: RuleConfiguration }) {
  const { identity } = useAuth()
  const [cost, setCost] = useState('100')
  const body = JSON.stringify({
    strategy_key: configuration.strategy_key,
    parameters: configuration.parameters,
    base_cost: cost.replace(',', '.'),
  })
  const errors = configurationErrors(configuration)
  const parameterIssue = Object.values(errors)[0]
  const preview = usePreview<Calculation>('/pricing-rules/preview', body, Boolean(cost) && !parameterIssue)
  const currency = identity?.company.currency || 'BRL'
  const value = (amount: string | null | undefined) => amount == null ? 'Indisponível' : moneyText(amount, currency)
  return <section className="trading-section"><h3>Teste sua regra</h3><MoneyField label="Custo para testar" currency={currency} value={cost} onChange={setCost} />
    <p role="status">{parameterIssue ? "Revise os parâmetros da regra." : preview.stale ? preview.data ? "Atualizando… Resultado anterior." : cost ? "Calculando…" : "Informe um custo para testar." : "Cálculo atualizado."}</p><div className="preview-result" aria-busy={!parameterIssue && preview.stale}>{parameterIssue ? <p role="alert">{parameterIssue}</p> : preview.error ? <p role="alert">{preview.error}</p> : !preview.data ? <p>Calculando…</p> : <><p role={preview.data.status === 'unavailable' ? 'alert' : undefined}>{preview.data.reason}</p><p className="metric-value">{value(preview.data.suggested_price)}</p><details><summary>Ver cálculo detalhado</summary><dl className="details"><div><dt>Custo informado</dt><dd>{value(preview.data.base_cost)}</dd></div><div><dt>Preço antes do arredondamento (aproximado)</dt><dd>{value(preview.data.price_before_adjustment)}</dd></div><div><dt>Ajuste aplicado</dt><dd>{value(preview.data.adjustment)}</dd></div><div><dt>Preço sugerido final</dt><dd>{value(preview.data.suggested_price)}</dd></div><div><dt>Taxas</dt><dd>{value(preview.data.details.fees_amount)}</dd></div><div><dt>Margem após taxas e custo adicional</dt><dd>{preview.data.details.resulting_margin_percent == null ? 'Indisponível' : `${decimalText(preview.data.details.resulting_margin_percent, 2)}%`}</dd></div></dl><p>Preço bruto exato: {preview.data.price_before_adjustment?.replace(".", ",")}</p><p>Margem exata: {preview.data.details.resulting_margin_percent?.replace(".", ",") ?? "Indisponível"}%</p></details></>}</div>
  </section>
}
