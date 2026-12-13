import type { ReactNode } from 'react'

export function MoneyValue({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <span className={['money-value', className].filter(Boolean).join(' ')} style={{ whiteSpace: 'nowrap' }}>{children}</span>
}
