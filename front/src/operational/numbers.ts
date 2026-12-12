export type DecimalOptions = { scale: number; max?: string; allowZero?: boolean }

export function canonicalDecimal(value: string, { scale, max, allowZero = true }: DecimalOptions): string | null {
  const text = value.trim()
  const match = /^(?:([0-9]+)(?:[.,]([0-9]+))?|[.,]([0-9]+))$/.exec(text)
  if (!match || text.length > 60) return null
  const whole = (match[1] || '0').replace(/^0+(?=\d)/, '')
  const fraction = match[2] || match[3] || ''
  if (fraction.length > scale) return null
  const scaled = BigInt(whole + fraction.padEnd(scale, '0'))
  if (!allowZero && scaled === 0n) return null
  if (max) {
    const [limit, limitFraction = ''] = max.split('.')
    const bound = BigInt(limit + limitFraction.padEnd(scale, '0').slice(0, scale))
    if (scaled > bound) return null
  }
  return fraction ? whole + '.' + fraction : whole
}

export function numericPaste(value: string, kind: 'currency' | 'percentage' | 'quantity' | 'integer', options: DecimalOptions) {
  let text = value.trim()
  if (kind === 'currency') text = text.replace(/^R\$\s*/, '')
  if (kind === 'percentage') text = text.replace(/\s*%$/, '')
  if (/^\d{1,3}(\.\d{3})+,\d+$/.test(text)) text = text.replaceAll('.', '').replace(',', '.')
  else if (/^\d{1,3}(\.\d{3})+$/.test(text)) {
    // One dot followed by three digits can be either decimal or a thousands separator.
    if (text.split('.').length === 2 && options.scale >= 3) return null
    text = text.replaceAll('.', '')
  }
  return canonicalDecimal(text, options)
}
