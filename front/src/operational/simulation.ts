export type Expense = { name: string; percent: string; fixed_amount: string; percent_cap: string | null }
export type Band = { minimum_price: string; maximum_price: string | null; commission_percent: string; fixed_fee: string }
export type FeeProfile = {
  id: string
  marketplace_key: 'tiktok_shop'
  mandatory_percent: string
  mandatory_fixed_fee: string
  mandatory_percent_cap: string | null
  bands: Band[]
  conditional_expenses: Expense[]
}

export type AppliedScenario = { discount: string; expenses: Expense[] }
export type Group = {
  group_id: string
  product_id: string
  product_name: string
  sku: string | null
  pricing_rule_id: string | null
  product_count: number
  total_cost: string | null
  reference_price: string | null
  estimated_gain: string | null
  reason: string | null
}

export type Settlement = {
  discount_percent: string
  effective_price: string
  commission: string
  fixed_fee: string
  mandatory_percent_fee: string
  mandatory_fixed_fee: string
  total_fees: string
  total_fees_with_conditional_expenses?: string
  estimated_gain: string
  estimated_receipt: string
  gain_after_all_conditional_expenses: string
  conditional_expenses: { name: string; amount: string }[]
}
export type Scenario = Settlement & { meets_target?: boolean | null; conditional_scenarios: (Settlement & { name: string })[] }
export type DiscountLimit = { maximum_discount_percent: string | null; target_gain: string }
export type PreviewItem = {
  reason: string | null
  costs: { total_cost: string | null } | null
  reference_price: string | null
  announced_price_used: string | null
  pricing_rule_id: string | null
  scenarios: Scenario[]
  recommendation: { announced_price: string | null; target_gain: string; promotion?: Settlement } | null
  discount_limits: { break_even?: DiscountLimit; target_gain?: DiscountLimit } | null
}

export function sameDiscount(first: string, second: string) {
  const normalize = (value: string) => value.includes('.') ? value.replace(/0+$/, '').replace(/\.$/, '') : value
  return normalize(first) === normalize(second)
}

export function hasAmount(value: string) { return /[1-9]/.test(value) }

export function comparisons(expenses: Expense[]) {
  const single = expenses.map(expense => ({ name: 'Com ' + expense.name, expenses: [expense] }))
  const live = expenses.find(expense => expense.name.trim().toLowerCase() === 'live')
  const shipping = expenses.find(expense => expense.name.trim().toLowerCase() === 'frete')
  if (live && shipping && expenses.length > 2) single.push({ name: 'Live + frete', expenses: [live, shipping] })
  if (expenses.length > 1) single.push({ name: 'Todas as despesas', expenses })
  return single
}

export function requestBody(value: unknown, method = 'POST'): RequestInit {
  return { method, body: JSON.stringify(value) }
}
