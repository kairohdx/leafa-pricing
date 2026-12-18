import { createContext, useContext, useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { UNSAFE_DataRouterContext, useBlocker, useSearchParams } from 'react-router-dom'
import { ChevronLeft, ChevronRight, Copy, LoaderCircle, X } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import { ApiError } from '../api/client'
import type { Page } from '../api/hooks'
import { canonicalDecimal, numericPaste, type DecimalOptions } from './numbers'

export { canonicalDecimal, type Page }

export function communicationError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 403) return 'Você não tem permissão para realizar esta ação.'
    if (error.status === 404) return 'Não encontramos este registro.'
    if (error.status === 422) return 'Confira os campos informados e tente novamente.'
  }
  return 'Não foi possível concluir a operação. Tente novamente.'
}

export function useDebounced<T>(value: T, delay = 350) {
  const [stable, setStable] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setStable(value), delay)
    return () => clearTimeout(timer)
  }, [delay, value])
  return stable
}

export function useQuery<T>(path: string | null, body?: string, enabled = true) {
  const { api, identity } = useAuth()
  const [revision, setRevision] = useState(0)
  const owner = path && identity ? JSON.stringify([identity.company.id, identity.user.id, path.split('?')[0]]) : ''
  const key = JSON.stringify([owner, path, body, revision])
  const active = Boolean(path && owner && enabled)
  const [result, setResult] = useState<{ key: string; owner: string; data?: T; error?: string; status?: number }>({ key: '', owner: '' })
  useEffect(() => {
    if (!active || !path || !owner) return
    const controller = new AbortController()
    void api<T>(path, { signal: controller.signal, ...(body === undefined ? {} : { method: 'POST', body }) })
      .then((data) => { if (!controller.signal.aborted) setResult({ key, owner, data }) })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setResult(previous => ({
          key, owner, data: previous.owner === owner ? previous.data : undefined, error: communicationError(error),
          status: error instanceof ApiError ? error.status : undefined,
        }))
      })
    return () => controller.abort()
  }, [api, path, body, key, owner, active])
  const data = owner && result.owner === owner ? result.data : undefined
  const current = Boolean(active && result.key === key && !result.error)
  return {
    data,
    loading: Boolean(active && result.key !== key),
    current,
    stale: data !== undefined && !current,
    error: active && result.key === key ? result.error : undefined,
    status: active && result.key === key ? result.status : undefined,
    reload: () => setRevision(value => value + 1),
  }
}

export function Button({ tone = 'secondary', className = '', type = 'button', ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: 'primary' | 'secondary' | 'tertiary' | 'danger' }) {
  return <button {...props} type={type} className={'op-button op-' + tone + ' ' + className} />
}

type InputProps = {
  label: string; value: string; onChange: (value: string) => void
  help?: string; error?: string; required?: boolean; maxLength?: number; placeholder?: string
  disabled?: boolean; name?: string; reserveErrorSpace?: boolean
}

function Field({ id, label, help, error, reserveErrorSpace = true, children }: { id: string; label: string; help?: string; error?: string; reserveErrorSpace?: boolean; children: ReactNode }) {
  return <div className="op-field"><label htmlFor={id}>{label}</label>{children}
    {help && <small id={id + '-help'}>{help}</small>}
    {reserveErrorSpace
      ? <small className="op-field-error op-error" id={id + '-error'} aria-hidden={!error}>{error || '\u00a0'}</small>
      : error && <small className="op-field-error op-error" id={id + '-error'}>{error}</small>}
  </div>
}

function describedBy(id: string, help?: string, error?: string) {
  return [help && id + '-help', error && id + '-error'].filter(Boolean).join(' ') || undefined
}

export function TextInput({ label, value, onChange, help, error, reserveErrorSpace, ...props }: InputProps & { type?: 'text' | 'search' }) {
  const id = useId()
  const [visited, setVisited] = useState(false)
  const hint = error || (visited && props.required && !value ? 'Preencha este campo.' : undefined)
  return <Field id={id} label={label} help={help} error={hint} reserveErrorSpace={reserveErrorSpace}><input
    {...props} id={id} value={value} aria-invalid={Boolean(hint)} onInvalid={() => setVisited(true)}
    aria-describedby={describedBy(id, help, hint)} onChange={event => onChange(event.currentTarget.value)} /></Field>
}

export function SearchInput(props: InputProps) {
  return <TextInput type="search" maxLength={180} {...props} reserveErrorSpace={false} />
}

export function SkuInput(props: InputProps) {
  return <TextInput maxLength={60} {...props} />
}

export function SelectInput({ label, value, onChange, help, error, children, disabled, required, name }: InputProps & { children: ReactNode }) {
  const id = useId()
  const [visited, setVisited] = useState(false)
  const hint = error || (visited && required && !value ? 'Selecione uma opção.' : undefined)
  return <Field id={id} label={label} help={help} error={hint}><select id={id} value={value} disabled={disabled}
    name={name} required={required} aria-invalid={Boolean(hint)} aria-describedby={describedBy(id, help, hint)}
    onInvalid={() => setVisited(true)}
    onChange={event => onChange(event.currentTarget.value)}>{children}</select></Field>
}

export function TextArea({ label, value, onChange, help, error, ...props }: InputProps) {
  const id = useId()
  return <Field id={id} label={label} help={help} error={error}><textarea
    {...props} id={id} value={value} aria-invalid={Boolean(error)} rows={3}
    aria-describedby={describedBy(id, help, error)} onChange={event => onChange(event.currentTarget.value)} /></Field>
}

type NumericProps = InputProps & Partial<DecimalOptions>
function NumericInput({ kind, label, value, onChange, help, error, scale = 6, max, allowZero = true, reserveErrorSpace, ...props }: NumericProps & { kind: 'currency' | 'percentage' | 'quantity' | 'integer' }) {
  const id = useId()
  const input = useRef<HTMLInputElement>(null)
  const clearedZero = useRef(false)
  const [editing, setEditing] = useState<string | null>(null)
  const [seenValue, setSeenValue] = useState(value)
  const [visited, setVisited] = useState(false)
  const [badPaste, setBadPaste] = useState(false)
  if (seenValue !== value) {
    setSeenValue(value)
    setEditing(null)
    setBadPaste(false)
  }
  const options = { scale, max, allowZero }
  const normalized = canonicalDecimal(value, options)
  const hint = error || (badPaste && 'Confira o separador decimal do valor colado.')
    || (visited && !value && props.required && 'Preencha este campo.')
    || (visited && value && normalized == null && (scale === 0 ? 'Informe um número inteiro válido.' : 'Informe um valor válido com até ' + scale + ' casas decimais.'))
    || undefined
  const formatted = normalized == null ? value : kind === 'currency'
    ? money(normalized).replace(/^R\$\s*/, '')
    : formatInput(kind === 'percentage' || kind === 'quantity' ? trimDecimalZeros(normalized) : normalized, 0)
  const invalidValue = Boolean(value && normalized == null)
  useEffect(() => {
    input.current?.setCustomValidity(invalidValue ? 'Confira o valor informado.' : '')
  }, [invalidValue])
  function change(text: string, canonical = canonicalDecimal(text, options)) {
    const next = canonical ?? text
    setSeenValue(next)
    setBadPaste(false)
    setEditing(text)
    onChange(next)
  }
  return <Field id={id} label={label} help={help} error={hint} reserveErrorSpace={reserveErrorSpace}><div className="op-numeric">
    {kind === 'currency' && <span aria-hidden="true">R$</span>}
    <input {...props} ref={input} id={id} inputMode={kind === 'integer' ? 'numeric' : 'decimal'}
      maxLength={props.maxLength ?? 60} value={editing ?? formatted} aria-invalid={Boolean(hint)}
      aria-describedby={describedBy(id, help, hint)}
      onFocus={() => {
        const isZero = normalized !== null && !/[1-9]/.test(normalized.replace(/\D/g, ''))
        if (isZero) {
          clearedZero.current = true
          change('')
        } else {
          clearedZero.current = false
          const focusedValue = normalized && (kind === 'percentage' || kind === 'quantity') ? trimDecimalZeros(normalized) : normalized
          setEditing(focusedValue?.replace('.', ',') ?? value)
        }
      }}
      onBlur={() => {
        setVisited(true)
        setEditing(null)
        if (!value && allowZero && (props.required || clearedZero.current)) onChange('0')
        clearedZero.current = false
      }}
      onInvalid={() => setVisited(true)}
      onChange={event => change(event.currentTarget.value)}
      onPaste={event => {
        const target = event.currentTarget
        const start = target.selectionStart ?? 0
        const end = target.selectionEnd ?? start
        const pasted = event.clipboardData.getData('text').trim()
        const replacingAll = start === 0 && end === target.value.length
        const parsed = replacingAll
          ? numericPaste(pasted, kind, options)
          : canonicalDecimal(target.value.slice(0, start) + pasted + target.value.slice(end), options)
        event.preventDefault()
        if (parsed == null) { setBadPaste(true); return }
        const next = parsed.replace('.', ',')
        change(next, parsed)
        requestAnimationFrame(() => {
          const cursor = replacingAll ? next.length : Math.min(start + pasted.length, next.length)
          target.setSelectionRange(cursor, cursor)
        })
      }} />
    {kind === 'percentage' && <span aria-hidden="true">%</span>}
  </div></Field>
}

function formatInput(canonical: string, minimumFraction: number) {
  const [whole, fraction = ''] = canonical.split('.')
  const digits = fraction.padEnd(minimumFraction, '0')
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, '.') + (digits ? ',' + digits : '')
}

function trimDecimalZeros(canonical: string) {
  const [whole, fraction = ''] = canonical.split('.')
  const significantFraction = fraction.replace(/0+$/, '')
  return whole + (significantFraction ? '.' + significantFraction : '')
}

export function CurrencyInput(props: NumericProps) {
  return <NumericInput kind="currency" scale={2} max="92233720368547758.07" {...props} />
}

export function PercentageInput(props: NumericProps) {
  return <NumericInput kind="percentage" max="100" {...props} />
}

export function QuantityInput(props: NumericProps) {
  return <NumericInput kind="quantity" max="9223372036854.775807" allowZero={false} {...props} />
}

export function IntegerInput(props: NumericProps) {
  return <NumericInput kind="integer" scale={0} {...props} />
}

function expandDecimal(value: string) {
  const match = /^(-?)(\d+)(?:\.(\d+))?[eE]([+-]?\d+)$/.exec(value)
  if (!match) return value
  const [, sign, whole, fraction = '', rawExponent] = match
  const exponent = Number(rawExponent)
  if (!Number.isInteger(exponent) || Math.abs(exponent) > 100) return value
  const digits = whole + fraction
  const pivot = whole.length + exponent
  if (pivot <= 0) return sign + '0.' + '0'.repeat(-pivot) + digits
  if (pivot >= digits.length) return sign + digits.padEnd(pivot, '0')
  return sign + digits.slice(0, pivot) + '.' + digits.slice(pivot)
}

export function decimal(value: string) {
  const plain = expandDecimal(value)
  return formatInput(plain.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, ''), 0)
}

function moneyDigits(value: string) {
  const plain = expandDecimal(value)
  const negative = plain.startsWith('-')
  const [whole, fraction = ''] = plain.replace(/^-/, '').split('.')
  const digits = BigInt(whole + fraction.padEnd(2, '0').slice(0, 2)) + (Number(fraction[2] || 0) >= 5 ? 1n : 0n)
  const padded = digits.toString().padStart(3, '0')
  return (negative && digits > 0n ? '-' : '') + padded.slice(0, -2) + '.' + padded.slice(-2)
}

export function money(value: string | null | undefined) {
  if (value == null || !/^-?\d+(?:\.\d+)?$/.test(expandDecimal(value))) return 'Não calculado'
  const digits = moneyDigits(value)
  return (digits.startsWith('-') ? '-R$\u00a0' : 'R$\u00a0') + formatInput(digits.replace(/^-/, ''), 2)
}

export function CopyPrice({ value }: { value: string }) {
  const [message, setMessage] = useState('')
  async function copy() {
    try {
      await navigator.clipboard.writeText(moneyDigits(value).replace('.', ','))
      setMessage('Preço copiado!')
    } catch {
      setMessage('Não foi possível copiar. Selecione o preço e copie manualmente.')
    }
  }
  return <span className="op-copy"><Button tone="tertiary" className="op-icon" title="Copiar preço" aria-label="Copiar preço" onClick={copy}><Copy size={16} aria-hidden="true" /></Button>
    {message && <span className="op-copy-feedback" role="status">{message}</span>}</span>
}

export function Pager({ page, onChange }: { page: Page<unknown>; onChange: (page: number) => void }) {
  if (!page.total) return null
  const first = (page.page - 1) * page.page_size + 1
  const last = Math.min(page.total, first + page.items.length - 1)
  return <nav className="op-pager" aria-label="Paginação"><span>{first <= last ? 'Mostrando ' + first + '–' + last + ' de ' + page.total : 'Página sem resultados'}</span>
    <div><Button tone="tertiary" className="op-icon" aria-label="Página anterior" disabled={!page.has_previous} onClick={() => onChange(page.page - 1)}><ChevronLeft size={18} /></Button>
      <span aria-current="page">{page.page}</span>
      <Button tone="tertiary" className="op-icon" aria-label="Próxima página" disabled={!page.has_next} onClick={() => onChange(page.page + 1)}><ChevronRight size={18} /></Button></div></nav>
}

export function Status({ loading, error, retry, message, loadingMessage, stale, staleMessage }: {
  loading?: boolean; error?: string; retry?: () => void; message?: string; loadingMessage?: string
  stale?: boolean; staleMessage?: string
}) {
  if (error) return <div className="op-notice op-error" role="alert">{error}{stale && <small role="status">{staleMessage || 'Os dados anteriores permanecem visíveis.'}</small>}{retry && <Button onClick={retry}>Tentar novamente</Button>}</div>
  if (stale) return <p className="op-result-stale" role="status">{staleMessage || 'Atualizando; os últimos dados carregados permanecem visíveis.'}</p>
  if (loading) return <p className="op-loading" role="status"><LoadingSpinner />{loadingMessage || message || 'Carregando...'}</p>
  return message ? <p role="status">{message}</p> : null
}

export function ResultMessage({ message, onExpire }: { message?: string; onExpire?: (message: string) => void }) {
  const [visible, setVisible] = useState(Boolean(message))
  useEffect(() => {
    if (!message) { setTimeout(() => setVisible(false), 0); return }
    setTimeout(() => setVisible(true), 0)
    const timeout = window.setTimeout(() => {
      setVisible(false)
      onExpire?.('') 
    }, 4000)
    return () => window.clearTimeout(timeout)
  }, [message, onExpire])
  return <p className="op-result-success" role="status" aria-hidden={!visible}>
    {visible ? message : '\u00a0'}
  </p>
}

export function LoadingSpinner() {
  return <LoaderCircle className="op-loading-spinner" size={20} strokeWidth={2.5} aria-hidden="true" />
}

type LayerProps = { title: string; children: ReactNode; onClose: () => void; dirty?: boolean; busy?: boolean }
const LayerClose = createContext<(() => void) | null>(null)

export function LayerCancel({ disabled }: { disabled?: boolean }) {
  const close = useContext(LayerClose)
  return <Button disabled={disabled} onClick={close ?? undefined}>Cancelar</Button>
}

function Layer({ title, children, onClose, dirty, busy, drawer = false }: LayerProps & { drawer?: boolean }) {
  const id = useId()
  const dialog = useRef<HTMLDialogElement>(null)
  const confirmationOrigin = useRef<HTMLElement | null>(null)
  const [confirmClose, setConfirmClose] = useState(false)
  useEffect(() => {
    const previous = document.activeElement
    const element = dialog.current
    element?.showModal()
    return () => {
      element?.close()
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus()
    }
  }, [])
  function continueEditing() {
    setConfirmClose(false)
    requestAnimationFrame(() => confirmationOrigin.current?.focus())
  }
  function close() {
    if (busy) return
    if (confirmClose) { continueEditing(); return }
    if (dirty) {
      confirmationOrigin.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
      setConfirmClose(true)
    } else onClose()
  }
  return <dialog ref={dialog} className={drawer ? 'op-layer op-drawer' : 'op-layer op-dialog'} aria-labelledby={id} aria-label={title} aria-modal="true"
    onCancel={event => { event.preventDefault(); close() }}>
    <header><h2 id={id}>{title}</h2><Button tone="tertiary" className="op-icon" aria-label="Fechar" disabled={busy} onClick={close}><X size={20} /></Button></header>
    <div className="op-layer-content">
      <div hidden={confirmClose}><LayerClose.Provider value={close}>{children}</LayerClose.Provider></div>
      {confirmClose && <div className="op-notice" role="status"><p>Você tem alterações não salvas. Deseja sair mesmo assim?</p>
        <div className="op-actions"><Button onClick={continueEditing} autoFocus>Continuar editando</Button><Button tone="danger" onClick={onClose}>Sair sem salvar</Button></div>
      </div>}
    </div>
  </dialog>
}

export function Dialog(props: LayerProps) { return <Layer {...props} /> }
export function Drawer(props: LayerProps) { return <Layer {...props} drawer /> }

function RouteGuard({ dirty }: { dirty: boolean }) {
  const blocker = useBlocker(dirty)
  return blocker.state === 'blocked' ? <Dialog title="Alterações não salvas" onClose={blocker.reset}>
    <p>Você tem alterações não salvas. Deseja sair mesmo assim?</p>
    <div className="op-actions"><Button onClick={blocker.reset} autoFocus>Continuar editando</Button>
      <Button tone="danger" onClick={blocker.proceed}>Sair sem salvar</Button></div>
  </Dialog> : null
}

export function GuardChanges({ dirty }: { dirty: boolean }) {
  const router = useContext(UNSAFE_DataRouterContext)
  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = '' }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])
  return router ? <RouteGuard dirty={dirty} /> : null
}

type QueryTab = {
  value: string
  label: string
}

type QueryTabsProps = {
  label: string
  param: string
  defaultValue: string
  tabs: QueryTab[]
  design?: 'primary' | 'secondary'
  clearParams?: string[]
}

export function QueryTabs({
  label,
  param,
  defaultValue,
  tabs,
  design = 'primary',
  clearParams = [],
}: QueryTabsProps) {
  const [params, setParams] = useSearchParams()
  const activeValue = params.get(param) ?? defaultValue

  function selectTab(value: string) {
    const next = new URLSearchParams(params)
    if (value === defaultValue) next.delete(param)
    else next.set(param, value)

    for (const key of clearParams) {
      next.delete(key)
    }

    setParams(next)
  }

  return (
    <nav
      className={`op-tabs op-tabs-${design}`}
      aria-label={label}
    >
      {tabs.map((tab) => (
        <button
          key={tab.value}
          type="button"
          aria-current={activeValue === tab.value ? 'page' : undefined}
          onClick={() => selectTab(tab.value)}
        >
          {tab.label}
        </button>
      ))}
    </nav>
  )}
