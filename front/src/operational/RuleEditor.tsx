import { useState, type FormEvent } from 'react'
import { useAuth } from '../auth/AuthProvider'
import { useFormAction } from '../api/hooks'
import { parameterError } from '../pages/trading/PricingCalculator'
import type { Rule } from '../pages/trading/types'
import { Button, CurrencyInput, Drawer, LayerCancel, PercentageInput, QuantityInput, SelectInput, Status, TextArea, TextInput } from './ui'

export const ruleStrategies = {
  markup_percent: { label: 'Acréscimo sobre o custo', help: 'Acréscimo sobre o custo: percentual acrescentado ao custo do produto.', fields: { percentage: 'Acréscimo sobre o custo' } },
  target_margin: { label: 'Margem sobre a venda', help: 'Margem sobre a venda: percentual do valor da venda que se deseja manter, conforme os custos considerados pela regra.', fields: { margin: 'Margem sobre a venda' } },
  margin_fees: { label: 'Margem com taxas', help: 'Margem com taxas: considera as taxas informadas na regra para calcular a referência.', fields: { margin: 'Margem sobre a venda', fees: 'Taxas consideradas na regra', fixed_cost: 'Custo adicional fixo' } },
  cost_multiplier: { label: 'Multiplicador do custo', help: 'Multiplicador do custo: multiplica o custo pelo valor informado.', fields: { multiplier: 'Multiplicador' } },
  fixed_addition: { label: 'Acréscimo fixo', help: 'Acréscimo fixo: adiciona um valor em reais ao custo.', fields: { addition: 'Acréscimo fixo' } },
}

export type RuleDraft = { strategy_key: string; parameters: Record<string, string> }
export type { Rule }

export function ruleDraft(strategy_key = 'markup_percent'): RuleDraft {
  const fields = ruleStrategies[strategy_key as keyof typeof ruleStrategies]?.fields ?? {}
  return { strategy_key, parameters: { rounding: 'none', ...Object.fromEntries(Object.keys(fields).map(field => [field, field === 'multiplier' ? '1' : '0'])) } }
}

export function RuleFields({ value, onChange, errors = {} }: { value: RuleDraft; onChange: (value: RuleDraft) => void; errors?: Record<string, string> }) {
  const definition = ruleStrategies[value.strategy_key as keyof typeof ruleStrategies]
  const [touched, setTouched] = useState<Record<string, boolean>>({})
  const parameters = value.parameters
  return <div className="op-stack">
    <SelectInput label="Como calcular o preço" value={value.strategy_key} onChange={key => { setTouched({}); onChange(ruleDraft(key)) }} help={definition?.help}
      error={errors.strategy_key} required>
      {!definition && <option value={value.strategy_key}>Selecione uma estratégia válida</option>}
      {Object.entries(ruleStrategies).map(([key, option]) => <option value={key} key={key}>{option.label}</option>)}
    </SelectInput>
    {definition && <>
      {Object.entries(definition.fields).map(([key, label]) => {
        const Input = key === 'addition' || key === 'fixed_cost' ? CurrencyInput : key === 'multiplier' ? QuantityInput : PercentageInput
        const fieldError = errors['parameters.' + key] || (touched[key] ? parameterError(key, parameters) : undefined)
        return <Input key={key} label={label} value={parameters[key] || ''} scale={12}
          max={key === 'margin' || key === 'fees' ? '100' : '92233720368547758.07'}
          error={fieldError} required onChange={text => {
            setTouched(previous => ({ ...previous, [key]: true }))
            onChange({ ...value, parameters: { ...parameters, [key]: text } })
          }} />
      })}
      <SelectInput label="Arredondamento do preço anunciado" help="Define a terminação do preço sugerido, sem alterar os valores derivados de descontos."
        value={parameters.rounding ?? 'none'} onChange={rounding => onChange({ ...value, parameters: { ...parameters, rounding } })}>
        <option value="none">Sem terminação comercial</option><option value="integer">Valor inteiro</option>
        <option value="ending_90">Terminar em ,90</option><option value="ending_99">Terminar em ,99</option>
      </SelectInput>
    </>}
  </div>
}

export function RuleDrawer({ item, onClose, onSaved, adding }: { item?: Rule; onClose: () => void; onSaved: (rule: Rule) => void; adding?: boolean }) {
  const { api } = useAuth()
  const [initial] = useState(() => item
    ? { name: item.name, description: item.description ?? '', is_default: item.is_default, strategy_key: item.strategy_key,
      parameters: Object.fromEntries(Object.entries(item.parameters).map(([key, value]) => [key, String(value ?? '')])) }
    : { name: '', description: '', is_default: false, ...ruleDraft() })
  const [draft, setDraft] = useState(initial)
  const form = useFormAction()
  const [invalid, setInvalid] = useState<Record<string, string>>({})
  async function submit(event: FormEvent) {
    event.preventDefault()
    const definition = ruleStrategies[draft.strategy_key as keyof typeof ruleStrategies]
    const fields = Object.keys(definition?.fields ?? {})
    const errors = Object.fromEntries(fields.flatMap(key => {
      const error = parameterError(key, draft.parameters)
      return error ? [['parameters.' + key, error]] : []
    }))
    if (!draft.name.trim()) errors.name = 'Informe o nome da regra.'
    if (!definition) errors.strategy_key = 'Selecione como calcular o preço.'
    setInvalid(errors)
    if (Object.keys(errors).length) return
    await form.run(async () => {
      const body = { ...draft, name: draft.name.trim(), description: draft.description.trim() || null,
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
      <RuleFields value={draft} onChange={value => setDraft({ ...draft, ...value })} errors={errors} />
      {!adding && <label><input type="checkbox" checked={draft.is_default}
        onChange={event => setDraft({ ...draft, is_default: event.target.checked })} /> Regra padrão</label>}
      <Status error={form.error} />
      <div className="op-actions op-actions-end"><LayerCancel disabled={form.busy} /><Button tone="primary" type="submit" disabled={form.busy}>
        {form.busy ? 'Salvando...' : adding ? 'Salvar e selecionar' : item ? 'Salvar alterações' : 'Salvar regra'}
      </Button></div>
    </form>
  </Drawer>
}
