import type { RuleConfiguration, StrategyKey } from '../pages/trading/types'
import { isStrategyKey } from '../pages/trading/PricingCalculator'

type StrategyPresentation = { name: string; description: string; example: string }

export const operationalStrategies: Record<StrategyKey, StrategyPresentation> = {
  markup_percent: {
    name: 'Acréscimo sobre custo produtivo',
    description: 'Aplica o percentual ao custo produtivo do produto. As taxas comerciais não entram na formação desse preço.',
    example: 'Com custo produtivo de R$ 100 e acréscimo de 30%, o preço antes do arredondamento é R$ 130.',
  },
  target_margin: {
    name: 'Margem sobre preço de venda',
    description: 'Define a margem como uma parte do preço de venda. As taxas comerciais não entram na formação desse preço.',
    example: 'Para obter margem de 20% sobre a venda, um custo produtivo de R$ 100 corresponde a preço de R$ 125 antes do arredondamento.',
  },
  margin_fees: {
    name: 'Margem com taxas comerciais',
    description: 'Define a margem sobre o preço de venda e considera taxas comerciais na formação do preço.',
    example: 'Com custo produtivo de R$ 100, a regra considera a margem definida e as taxas escolhidas abaixo.',
  },
  markup_fees: {
    name: 'Acréscimo sobre custo total',
    description: 'Aplica o percentual ao custo produtivo somado às taxas obrigatórias do perfil comercial.',
    example: 'Se as taxas obrigatórias forem R$ 10,00 para um custo produtivo de R$ 100,00, o percentual incide sobre R$ 110,00.',
  },
  cost_multiplier: {
    name: 'Multiplicar custo produtivo',
    description: 'Multiplica o custo produtivo pelo fator informado. As taxas comerciais não entram na formação desse preço.',
    example: 'Com custo produtivo de R$ 100 e fator 2,5, o preço antes do arredondamento é R$ 250.',
  },
  fixed_addition: {
    name: 'Acréscimo fixo sobre custo produtivo',
    description: 'Soma um valor fixo ao custo produtivo. As taxas comerciais não entram na formação desse preço.',
    example: 'Com custo produtivo de R$ 100 e acréscimo fixo de R$ 25, o preço antes do arredondamento é R$ 125.',
  },
  fixed_gain: {
    name: 'Ganho fixo por unidade',
    description: 'O preço considera o custo do produto, as taxas obrigatórias do perfil comercial e o ganho que você deseja por unidade.',
    example: 'Com custo de R$ 12,00, comissão de 10%, tarifa fixa de R$ 4,00 e ganho desejado de R$ 2,50, o preço é R$ 20,56.',
  },
}

export function strategyName(key: string) {
  return isStrategyKey(key) ? operationalStrategies[key].name : 'Estratégia não reconhecida'
}

export function strategyDescription(configuration: RuleConfiguration) {
  if (configuration.strategy_key !== 'margin_fees') return operationalStrategies[configuration.strategy_key].description
  return configuration.parameters.fee_source === 'profile'
    ? 'Define a margem sobre o preço de venda e considera as taxas obrigatórias do perfil comercial.'
    : 'Define a margem sobre o preço de venda e considera os percentuais e o valor fixo informados nesta regra.'
}

export function strategyExample(configuration: RuleConfiguration) {
  if (configuration.strategy_key !== 'margin_fees') return operationalStrategies[configuration.strategy_key].example
  return configuration.parameters.fee_source === 'profile'
    ? 'Com custo produtivo de R$ 100, a regra considera a margem definida e as taxas obrigatórias do perfil.'
    : 'Com custo produtivo de R$ 100, a regra considera a margem, os percentuais e o valor fixo desta regra.'
}

export function strategyFieldLabel(strategy: StrategyKey, key: string, fallback: string) {
  if (strategy === 'fixed_gain' && key === 'gain') return 'Quanto deseja ganhar por unidade? (R$)'
  if (strategy === 'markup_percent' && (key === 'percentage' || fallback === 'Acréscimo (%)')) return 'Acréscimo sobre custo produtivo (%)'
  if (strategy === 'markup_fees' && (key === 'percentage' || fallback === 'Markup sobre custo (%)')) return 'Acréscimo sobre custo total (%)'
  return fallback
}

export function roundingDescription(configuration: RuleConfiguration) {
  switch (configuration.parameters.rounding) {
    case 'none': return 'Sem terminação comercial. O preço mantém o mínimo calculado.'
    case 'integer': return 'Arredonda para cima até um valor inteiro, sem ficar abaixo do mínimo calculado.'
    case 'ending_90': return 'Usa a terminação mínima ,90. Pode manter centavos acima de ,90 para não ficar abaixo do mínimo calculado.'
    case 'ending_99': return 'Eleva para ,99 quando necessário, sem ficar abaixo do mínimo calculado.'
  }
}
