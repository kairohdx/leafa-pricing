import { timezones as zones } from '../../components/dates'
import { CurrencyField } from '../../components/ValueFields'
import { Field, SelectField } from '../../components/Forms'

export type CompanyDraft = { name: string; currency: string; timezone: string }
export const emptyCompany: CompanyDraft = { name: '', currency: 'BRL', timezone: 'America/Sao_Paulo' }

export function CompanyFields({ value, onChange, errors, prefix = '' }: {
  value: CompanyDraft; onChange: (value: CompanyDraft) => void; errors: Record<string, string>; prefix?: string
}) {
  return <div className="form-grid">
    <Field label="Nome da empresa" required maxLength={255} autoComplete="organization" value={value.name} error={errors[`${prefix}name`]} onChange={(event) => onChange({ ...value, name: event.target.value })} />
    <CurrencyField error={errors[`${prefix}currency`]} value={value.currency} onChange={currency => onChange({ ...value, currency })} />
    <SelectField error={errors[`${prefix}timezone`]} label="Fuso horário" value={value.timezone} onChange={timezone => onChange({ ...value, timezone })}>{!zones[value.timezone] && <option value={value.timezone}>{value.timezone}</option>}{Object.entries(zones).map(([zone, label]) => <option key={zone} value={zone}>{label}</option>)}</SelectField>
  </div>
}
