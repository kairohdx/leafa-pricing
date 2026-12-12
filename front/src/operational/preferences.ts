import { createContext, useContext } from 'react'
import { canonicalDecimal } from './numbers'

export type Theme = 'light' | 'dark' | 'system'
export type SimulationPreferences = {
  referenceDiscount: string
  startDiscount: string
  endDiscount: string
  stepDiscount: string
  showBreakEven: boolean
  showTarget: boolean
}

export const defaultSimulation: SimulationPreferences = {
  referenceDiscount: '25', startDiscount: '0', endDiscount: '60', stepDiscount: '5',
  showBreakEven: true, showTarget: true,
}

type Preferences = {
  theme: Theme
  setTheme: (value: Theme) => void
  economy: boolean
  setEconomy: (value: boolean) => void
  simulation: SimulationPreferences
  setSimulation: (value: SimulationPreferences) => void
}

export const PreferencesContext = createContext<Preferences | null>(null)

export function usePreferences() {
  const value = useContext(PreferencesContext)
  if (!value) throw new Error('OperationalLayout is required')
  return value
}

export function readPreference(key: string): unknown {
  try { return JSON.parse(localStorage.getItem(key) || 'null') }
  catch { return null }
}

export function writePreference(key: string, value: unknown) {
  try { localStorage.setItem(key, JSON.stringify(value)) }
  catch { /* The preference remains active for this session. */ }
}

export function normalizeSimulation(value: unknown): SimulationPreferences {
  if (!value || typeof value !== 'object') return defaultSimulation
  const row = value as Partial<SimulationPreferences>
  const percent = (input: unknown) => typeof input === 'string'
    ? canonicalDecimal(input, { scale: 6, max: '100' }) : null
  const referenceDiscount = percent(row.referenceDiscount) ?? defaultSimulation.referenceDiscount
  const startDiscount = percent(row.startDiscount)
  const endDiscount = percent(row.endDiscount)
  const stepDiscount = percent(row.stepDiscount)
  const useRange = startDiscount != null && endDiscount != null && stepDiscount != null
    && discountSteps(startDiscount, endDiscount, stepDiscount, referenceDiscount) != null
  return {
    referenceDiscount,
    startDiscount: useRange ? startDiscount : defaultSimulation.startDiscount,
    endDiscount: useRange ? endDiscount : defaultSimulation.endDiscount,
    stepDiscount: useRange ? stepDiscount : defaultSimulation.stepDiscount,
    showBreakEven: typeof row.showBreakEven === 'boolean' ? row.showBreakEven : defaultSimulation.showBreakEven,
    showTarget: typeof row.showTarget === 'boolean' ? row.showTarget : defaultSimulation.showTarget,
  }
}

export function discountSteps(start: string, end: string, step: string, applied: string): string[] | null {
  function units(value: string) {
    const normalized = canonicalDecimal(value, { scale: 6, max: '100' })
    if (normalized == null) return null
    const [whole, fraction = ''] = normalized.split('.')
    return BigInt(whole + fraction.padEnd(6, '0'))
  }
  const first = units(start), last = units(end), interval = units(step), current = units(applied)
  if (first == null || last == null || interval == null || current == null || first > last || interval <= 0n) return null
  if ((last - first) / interval >= 50n) return null
  const points = new Set([last, current])
  for (let next = first; next <= last; next += interval) points.add(next)
  if (points.size > 50) return null
  return [...points].sort((a, b) => a < b ? -1 : a > b ? 1 : 0).map((item) => {
    const value = item.toString().padStart(7, '0')
    return (value.slice(0, -6) + '.' + value.slice(-6)).replace(/\.?0+$/, '')
  })
}
