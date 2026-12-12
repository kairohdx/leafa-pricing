import { useState, type FormEvent } from 'react'
import { useAuth } from '../auth/AuthProvider'
import { useFormAction } from '../api/hooks'
import {
  changeFeeSource,
  configurationErrors,
  configurationFields,
  createRuleConfiguration,
  isRoundingPolicy,
  isStrategyKey,
  updateConfigurationField,
  updateConfigurationRounding,
} from '../pages/trading/PricingCalculator'
import type { Rule, RuleConfiguration, StrategyKey } from '../pages/trading/types'
import { operationalStrategies, roundingDescription, strategyDescription, strategyExample, strategyFieldLabel } from './strategies'
import { Button, CurrencyInput, Drawer, LayerCancel, PercentageInput, QuantityInput, SelectInput, Status, TextArea, TextInput } from './ui'

export type RuleDraft = RuleConfiguration
export type { Rule }

export function ruleDraft(strategy_key: StrategyKey = 'markup_percent'): RuleDraft {
  return createRuleConfiguration(strategy_key)
}

export function RuleFields({ value, onChange, errors = {} }: { value: RuleDraft; onChange: (value: RuleDraft) => void; errors?: Record<string, string> }) {
  const [touched, setTouched] = useState<Record<string, boolean>>({})
  const fields = configurationFields(value)
  return <div className="op-stack">
    <SelectInput label="Como calcular o preço" value={value.strategy_key} onChange={key => {
      if (isStrategyKey(key)) { setTouched({}); onChange(ruleDraft(key)) }
    }} error={errors.strategy_key} required>
      {Object.entries(operationalStrategies).map(([key, option]) => <option value={key} key={key}>{option.name}</option>)}
    </SelectInput>
    <div className="op-rule-explanation" aria-label="Exemplo da estratégia selecionada">
      <p>{strategyDescription(value)}</p>
      <p><strong>Exemplo:</strong> {strategyExample(value)}</p>
    </div>
    {value.strategy_key === 'margin_fees' && <>
      <SelectInput label="Origem das taxas" value={value.parameters.fee_source} onChange={source => {
        if (source === 'manual' || source === 'profile') onChange(changeFeeSource(value, source))
      }}>
        <option value="manual">Taxas manuais</option><option value="profile">Perfil comercial da empresa</option>
      </SelectInput>
    </>}
    {fields.map(({ key, label, kind, value: fieldValue }) => {
      const visibleLabel = strategyFieldLabel(value.strategy_key, key, label)
      const fieldError = errors['parameters.' + key]
        || (touched[key] ? configurationErrors(value)['parameters.' + key] : undefined)
      const onFieldChange = (text: string) => {
        setTouched(previous => ({ ...previous, [key]: true }))
        onChange(updateConfigurationField(value, key, text))
      }
      if (kind === 'money') return <CurrencyInput key={key} label={visibleLabel} value={fieldValue} scale={12}
        max="92233720368547758.07" error={fieldError} required onChange={onFieldChange} />
      if (kind === 'number') return <QuantityInput key={key} label={visibleLabel} value={fieldValue} scale={12}
        max="92233720368547758.07" error={fieldError} required onChange={onFieldChange} />
      return <PercentageInput key={key} label={visibleLabel} value={fieldValue} scale={12}
        max={key === 'margin' || key === 'fees' ? '100' : '92233720368547758.07'}
        error={fieldError} required onChange={onFieldChange} />
    })}
    <SelectInput label="Arredondamento do preço anunciado"
      value={value.parameters.rounding} onChange={rounding => {
        if (isRoundingPolicy(rounding)) onChange(updateConfigurationRounding(value, rounding))
      }}>
      <option value="none">Sem terminação comercial</option><option value="integer">Valor inteiro</option>
      <option value="ending_90">Terminação mínima ,90</option><option value="ending_99">Terminação mínima ,99</option>
    </SelectInput>
    <p className="op-muted">{roundingDescription(value)}</p>
  </div>
}

export function RuleDrawer({ item, onClose, onSaved, adding }: { item?: Rule; onClose: () => void; onSaved: (rule: Rule) => void; adding?: boolean }) {
  const { api } = useAuth()
  const [initial] = useState(() => ({
    name: item?.name ?? '',
    description: item?.description ?? '',
    is_default: item?.is_default ?? false,
    configuration: item ?? ruleDraft(),
  }))
  const [draft, setDraft] = useState(initial)
  const form = useFormAction()
  const [invalid, setInvalid] = useState<Record<string, string>>({})
  async function submit(event: FormEvent) {
    event.preventDefault()
    const errors = configurationErrors(draft.configuration)
    if (!draft.name.trim()) errors.name = 'Informe o nome da regra.'
    setInvalid(errors)
    if (Object.keys(errors).length) return
    await form.run(async () => {
      const body = {
        name: draft.name.trim(),
        description: draft.description.trim() || null,
        is_default: draft.is_default,
        strategy_key: draft.configuration.strategy_key,
        parameters: draft.configuration.parameters,
        ...(item ? { expected_version: item.version } : {}) }
      onSaved(await api<Rule>('/pricing-rules' + (item ? '/' + item.id : ''),
        { method: item ? 'PATCH' : 'POST', body: JSON.stringify(body) }))
    }, { conflict: 'Esta regra foi alterada em outra sessão. Reabra a regra para editar a versão atual.' })
  }
  const errors = { ...form.fields, ...invalid }
  return <Drawer title={item ? 'Editar regra de preço' : 'Nova regra de preço'} onClose={onClose} busy={form.busy}
    dirty={JSON.stringify(initial) !== JSON.stringify(draft)}>
    <form className="op-form" onSubmit={submit}>
      {adding && <p className="op-muted">A regra ficará disponível para outros produtos também.</p>}
      <TextInput label="Nome da regra" required maxLength={180} value={draft.name}
        onChange={name => setDraft({ ...draft, name })} error={errors.name} />
      {!adding && <TextArea label="Descrição (opcional)" value={draft.description}
        onChange={description => setDraft({ ...draft, description })} />}
      <RuleFields value={draft.configuration} onChange={configuration => setDraft({ ...draft, configuration })} errors={errors} />
      {!adding && <label><input type="checkbox" checked={draft.is_default}
        onChange={event => setDraft({ ...draft, is_default: event.target.checked })} /> Regra padrão</label>}
      <Status error={form.error} />
      <div className="op-actions op-actions-end"><LayerCancel disabled={form.busy} /><Button tone="primary" type="submit" disabled={form.busy}>
        {form.busy ? 'Salvando...' : adding ? 'Salvar e selecionar' : item ? 'Salvar alterações' : 'Salvar regra'}
      </Button></div>
    </form>
  </Drawer>
}
