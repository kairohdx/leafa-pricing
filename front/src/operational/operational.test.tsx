import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { createMemoryRouter, Route, RouterProvider, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider, useAuth } from '../auth/AuthProvider'
import { MoneyValue } from '../components/MoneyValue'
import { OperationalHome, OperationalLayout, ThemeSelect } from './OperationalLayout'
import { UnitField } from './catalog'
import { ProductEditor, ProductList } from './Products'
import { Settings } from './Settings'
import { Supplies } from './Supplies'
import { Button, CopyPrice, CurrencyInput, IntegerInput, PercentageInput, QuantityInput, SearchInput, money, useQuery } from './ui'
import { canonicalDecimal, numericPaste } from './numbers'
import { defaultSimulation, discountSteps, normalizeSimulation, usePreferences } from './preferences'

const user = { id: 'user-1', company_id: 'company-1', username: 'ana', name: 'Ana', role: 'admin' }
const company = { id: 'company-1', name: 'Ateliê Ana', currency: 'BRL' }
const units = [
  { id: '1', code: 'kg', name: 'Quilograma', symbol: 'kg', dimension_id: 'mass' },
  { id: '2', code: 'g', name: 'Grama', symbol: 'g', dimension_id: 'mass' },
  { id: '3', code: 'm', name: 'Metro', symbol: 'm', dimension_id: 'length' },
]
const material = { id: 'm1', name: 'Resina', purchase_cost: '70.00', purchase_quantity: '1.000000', purchase_unit_code: 'kg', unit_cost: '70.00', product_count: 2 }
const stage = { id: 's1', name: 'Corte', cost_per_unit: '5.00', description: null, product_count: 1 }
const rule = { id: 'r1', name: 'Acréscimo de 25%', strategy_key: 'markup_percent', parameters: { percentage: '25', rounding: 'none' } }
const feeProfile = { id: 'fee', marketplace_key: 'tiktok_shop', mandatory_percent: '5.000000', mandatory_fixed_fee: '1.00', mandatory_percent_cap: '10.00',
  bands: [{ minimum_price: '0.00', maximum_price: null, commission_percent: '10.000000', fixed_fee: '2.00' }], conditional_expenses: [] }
const product = { id: 'p1', name: 'Peça artesanal', sku: 'PECA', description: null, archived_at: null,
  pricing_rule_id: rule.id, pricing_rule: rule, materials: [{ material_id: material.id, quantity: '125', unit_code: 'g' }],
  production_stages: [{ stage, quantity: '1' }], material_records: [material] }
const fetchMock = vi.fn<typeof fetch>()
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status })
const page = (items: unknown[]) => ({ items, total: items.length, page: 1, page_size: 20, total_pages: 1, has_previous: false, has_next: false })
const preview = { material_cost: '8.75', production_cost: '5.00', total_cost: '13.75', reference_price: '10.94', estimated_gain: '0.24', effective_price: '8.21', reason: null,
  materials: [{ material_id: material.id, cost: '8.75' }], production_stages: [{ production_stage_id: stage.id, cost: '5.00' }] }

async function baseline(target: RequestInfo | URL, init?: RequestInit) {
  const path = String(target).replace(/^.*?\/api/, '').split('?')[0]
  if (path === '/auth/me') return json(user)
  if (path === '/companies/me') return json(company)
  if (path === '/units') return json(page(units))
  if (path === '/operational/materials') return json(page([material]))
  if (path === '/operational/production-stages') return json(page([stage]))
  if (path === '/operational/materials/preview') return json({ unit_cost: '70.00' })
  if (path === '/operational/products/preview') return json(preview)
  if (path === '/operational/products/sku-availability')return json({ available: true }) 
  if (path === '/operational/products/p1') return json(product)
  if (path === '/materials' && init?.method === 'POST') return json(material, 201)
  if (path === '/production-stages' && init?.method === 'POST') return json(stage, 201)
  if (path === '/pricing-rules') return json(page([rule]))
  return json(page([]))
}

function Config() {
  const { economy, setEconomy } = usePreferences()
  return <><ThemeSelect /><label><input type="checkbox" checked={economy} onChange={event => setEconomy(event.target.checked)} /> Modo econômico</label></>
}

function ReadyWorkspace() {
  const { status } = useAuth()
  return status === 'authenticated' ? <OperationalLayout /> : null
}

function mount(path: string) {
  const router = createMemoryRouter([{ path: '*', element: <AuthProvider><Routes>
    <Route path="/operacao" element={<ReadyWorkspace />}>
      <Route index element={<OperationalHome />} />
      <Route path="produtos" element={<ProductList />} />
      <Route path="produtos/novo" element={<ProductEditor />} />
      <Route path="produtos/:id" element={<ProductEditor />} />
      <Route path="insumos" element={<Supplies />} />
      <Route path="configuracoes" element={<><Settings /><Config /></>} />
    </Route>
    <Route index element={<h1>Administração</h1>} />
  </Routes></AuthProvider> }], { initialEntries: [path] })
  return render(<RouterProvider router={router} />)
}

beforeEach(() => {
  localStorage.clear()
  fetchMock.mockReset().mockImplementation(baseline)
  vi.stubGlobal('fetch', fetchMock)
  sessionStorage.setItem('leafa.session', JSON.stringify({ access_token: 'local-test', expires_at: new Date(Date.now() + 60000).toISOString() }))
})

describe('inputs operacionais', () => {
  it('mostra a unidade como texto quando existe apenas uma unidade compatível', () => {
    render(<UnitField label="Unidade de consumo: Etiqueta" units={[{ id: '1', code: 'un', name: 'Unidade', symbol: 'un', dimension_id: 'quantity' }]}
      value="un" baseCode="un" showSingleAsText onChange={vi.fn()} />)
    expect(screen.getByText('un')).toBeVisible()
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  })

  it('mantém símbolo, sinal e quantia monetária na mesma unidade de texto', () => {
    expect(money('12.00')).toBe('R$\u00a012,00')
    expect(money('-12.00')).toBe('-R$\u00a012,00')
  })

  it('não reserva o espaço de erro dos campos nas barras de busca', () => {
    render(<SearchInput label="Buscar produtos" value="" onChange={vi.fn()} />)
    expect(screen.getByLabelText('Buscar produtos').closest('.op-field')?.querySelector('.op-field-error')).toBeNull()
  })

  it('oculta zeros decimais finais na visualização sem alterar a precisão original', async () => {
    const person = userEvent.setup()
    function LoadedValues() {
      const [rate, setRate] = useState('10.000000')
      const [fraction, setFraction] = useState('0.125000')
      const [amount, setAmount] = useState('12.340000')
      const [quantity, setQuantity] = useState('1.000000')
      return <div>
        <PercentageInput label="Taxa" value={rate} scale={12} onChange={setRate} />
        <PercentageInput label="Fração" value={fraction} scale={12} onChange={setFraction} />
        <CurrencyInput label="Valor monetário" value={amount} scale={12} onChange={setAmount} />
        <QuantityInput label="Quantidade carregada" value={quantity} onChange={setQuantity} />
        <output data-testid="loaded-values">{[rate, fraction, amount, quantity].join('|')}</output>
      </div>
    }
    render(<LoadedValues />)

    const rate = screen.getByLabelText('Taxa')
    const fraction = screen.getByLabelText('Fração')
    const amount = screen.getByLabelText('Valor monetário')
    const quantity = screen.getByLabelText('Quantidade carregada')
    expect(rate).toHaveValue('10')
    expect(fraction).toHaveValue('0,125')
    expect(amount).toHaveValue('12,34')
    expect(quantity).toHaveValue('1')
    await person.click(rate)
    expect(rate).toHaveValue('10')
    expect(screen.getByTestId('loaded-values')).toHaveTextContent('10.000000|0.125000|12.340000|1.000000')
    await person.click(amount)
    expect(amount).toHaveValue('12,340000')
    fireEvent.blur(amount)
    expect(amount).toHaveValue('12,34')
    await person.click(quantity)
    expect(quantity).toHaveValue('1')
    fireEvent.blur(quantity)
    expect(quantity).toHaveValue('1')
    expect(screen.getByTestId('loaded-values')).toHaveTextContent('10.000000|0.125000|12.340000|1.000000')
  })

  function Fields() {
    const [price, setPrice] = useState('')
    const [quantity, setQuantity] = useState('')
    const [percent, setPercent] = useState('')
    const [number, setNumber] = useState('')
    return <div>
      <CurrencyInput label="Valor" value={price} onChange={setPrice} />
      <QuantityInput label="Quantidade" value={quantity} onChange={setQuantity} />
      <PercentageInput label="Desconto" value={percent} onChange={setPercent} />
      <IntegerInput label="Inteiro" value={number} onChange={setNumber} max="1000" />
      <output data-testid="values">{[price, quantity, percent, number].join('|')}</output>
    </div>
  }

  function FocusFields() {
    const [price, setPrice] = useState('0')
    const [percent, setPercent] = useState('0')
    const [quantity, setQuantity] = useState('4.5')
    const [optional, setOptional] = useState('')
    return <div>
      <CurrencyInput label="Preço" value={price} onChange={setPrice} required />
      <PercentageInput label="Percentual" value={percent} onChange={setPercent} required />
      <QuantityInput label="Quantidade" value={quantity} onChange={setQuantity} required />
      <CurrencyInput label="Limite opcional" value={optional} onChange={setOptional} />
      <output data-testid="focus-values">{[price, percent, quantity, optional].join('|')}</output>
    </div>
  }

  it('aceita colagem brasileira, edição no cursor, zero, seleção e exclusão', async () => {
    const person = userEvent.setup()
    render(<Fields />)
    const price = screen.getByLabelText('Valor')
    await person.click(price)
    fireEvent.paste(price, { clipboardData: { getData: () => 'R$ 1.250,90' } })
    expect(screen.getByTestId('values')).toHaveTextContent('1250.90|||')
    await person.keyboard('{End}{Backspace}5')
    await person.tab()
    expect(price).toHaveValue('1.250,95')
    const quantity = screen.getByLabelText('Quantidade')
    await person.type(quantity, '0,000001')
    expect(screen.getByTestId('values')).toHaveTextContent('1250.95|0.000001||')
    await person.type(screen.getByLabelText('Desconto'), '0')
    await person.type(screen.getByLabelText('Inteiro'), '150')
    expect(screen.getByTestId('values')).toHaveTextContent('1250.95|0.000001|0|150')
    await person.click(quantity)
    await person.keyboard('{Control>}a{/Control}{Backspace}')
    expect(quantity).toHaveValue('')
    expect(screen.getByTestId('values')).toHaveTextContent('1250.95||0|150')
  })

  it('rejeita colagens ambíguas ou precisão fora do contrato', () => {
    expect(numericPaste('1.234', 'quantity', { scale: 6 })).toBeNull()
    expect(numericPaste('1.234,125', 'quantity', { scale: 6 })).toBe('1234.125')
    expect(numericPaste('25,50%', 'percentage', { scale: 6, max: '100' })).toBe('25.50')
    expect(numericPaste('1250.90', 'currency', { scale: 2 })).toBe('1250.90')
    expect(canonicalDecimal('0.0000001', { scale: 6 })).toBeNull()
    expect(canonicalDecimal('0', { scale: 6, allowZero: false })).toBeNull()
    expect(canonicalDecimal('100.000001', { scale: 6, max: '100' })).toBeNull()
    expect(canonicalDecimal('92233720368547758.07', { scale: 2, max: '92233720368547758.07' })).toBe('92233720368547758.07')
    expect(canonicalDecimal('92233720368547758.08', { scale: 2, max: '92233720368547758.07' })).toBeNull()
    expect(discountSteps('0', '60', '30', '25')).toEqual(['0', '25', '30', '60'])
    expect(discountSteps('0', '100', '1', '25')).toBeNull()
    expect(normalizeSimulation({ startDiscount: 'erro' })).toEqual(defaultSimulation)
  })

  it('limpa zeros ao focar e restaura apenas quando zero é válido', async () => {
    const person = userEvent.setup()
    render(<FocusFields />)

    const price = screen.getByLabelText('Preço')
    await person.click(price)
    expect(price).toHaveValue('')
    await person.tab()
    expect(price).toHaveValue('0,00')

    const percent = screen.getByLabelText('Percentual')
    expect(percent).toHaveValue('')
    await person.tab()
    expect(percent).toHaveValue('0')

    const quantity = screen.getByLabelText('Quantidade')
    await person.click(quantity)
    expect(quantity).toHaveValue('4,5')
    await person.keyboard('{Control>}a{/Control}{Backspace}')
    await person.tab()
    expect(quantity).toHaveValue('')

    const optional = screen.getByLabelText('Limite opcional')
    await person.click(optional)
    await person.tab()
    expect(optional).toHaveValue('')
  })

  it('permite digitar decimais naturalmente e remove zeros à esquerda ao sair', async () => {
    const person = userEvent.setup()
    render(<FocusFields />)

    const price = screen.getByLabelText('Preço')
    await person.click(price)
    await person.type(price, '04,55')
    expect(price).toHaveValue('04,55')
    await person.tab()
    expect(price).toHaveValue('4,55')
  })

  it('copia texto decimal e informa sucesso apenas após escrever', async () => {
    const person = userEvent.setup()
    const clipboard = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error('blocked'))
    render(<CopyPrice value="29.99" />)
    await person.click(screen.getByRole('button', { name: 'Copiar preço' }))
    expect(clipboard).toHaveBeenCalledWith('29,99')
    expect(await screen.findByRole('status')).toHaveTextContent('Preço copiado!')
    await person.click(screen.getByRole('button', { name: 'Copiar preço' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Não foi possível copiar')
    clipboard.mockRestore()
  })
})

it('mantém símbolo, sinal e quantia monetária na mesma unidade visual', () => {
  const { container } = render(<MoneyValue>-R$ 12,00</MoneyValue>)
  expect(container.firstElementChild).toHaveStyle({ whiteSpace: 'nowrap' })
})

it('mantém preferências por usuário e respeita a ordem do menu', async () => {
  const person = userEvent.setup()
  const app = mount('/operacao/configuracoes')
  const menu = await screen.findByRole('navigation', { name: 'Menu operacional' })
  expect(within(menu).getAllByRole('link').map(link => link.textContent)).toEqual(['Início', 'Produtos', 'Precificação', 'Insumos', 'Configurações'])
  await person.selectOptions(screen.getByLabelText('Tema'), 'dark')
  await person.click(screen.getByLabelText('Modo econômico'))
  expect(app.container.querySelector('.op')).toHaveAttribute('data-theme', 'dark')
  expect(app.container.querySelector('.op')).toHaveAttribute('data-economy', 'true')
  app.unmount()
  const reopened = mount('/operacao')
  await screen.findByRole('heading', { name: 'O que vamos fazer hoje?' })
  expect(reopened.container.querySelector('.op')).toHaveAttribute('data-theme', 'dark')
  expect(reopened.container.querySelector('.op')).toHaveAttribute('data-economy', 'true')
})

it('explica taxas e limites e organiza as ações de faixas e despesas no cabeçalho', async () => {
  const person = userEvent.setup()
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).endsWith('/marketplace-fee-profiles')) return json([feeProfile])
    return baseline(target, init)
  })
  mount('/operacao/configuracoes?aba=taxas')

  expect(await screen.findByLabelText('Taxa percentual obrigatória')).toHaveAccessibleDescription(/percentual descontado/i)
  expect(screen.getByLabelText('Taxa fixa obrigatória')).toHaveAccessibleDescription(/valor em reais descontado uma vez/i)
  expect(screen.getByLabelText('Limite monetário da taxa percentual (opcional)')).toHaveAccessibleDescription(/não limita a taxa fixa/i)

  const bands = screen.getByRole('group', { name: 'Comissões por faixa de preço' })
  await person.click(within(bands).getByRole('button', { name: /Adicionar faixa/ }))
  expect(within(bands).getByRole('region', { name: 'Faixa 2' })).toBeVisible()
  expect(within(within(bands).getByRole('region', { name: 'Faixa 1' })).getByLabelText('Comissão (%)'))
    .toHaveAccessibleDescription(/preço da venda após o desconto/)

  const expenses = screen.getByRole('group', { name: 'Despesas adicionais' })
  await person.click(within(expenses).getByRole('button', { name: /Adicionar despesa/ }))
  const expense = within(expenses).getByRole('region', { name: 'Despesa 1' })
  expect(within(expense).getByLabelText('Valor fixo por venda (R$)')).toHaveAccessibleDescription(/cada cenário que inclui/)
  expect(within(expense).getByLabelText('Limite monetário do percentual (opcional)')).toHaveAccessibleDescription(/não limita o valor fixo/i)
})

it('preserva o produto durante o drawer, converte consumo via API e salva a composição em uma requisição', async () => {
  const person = userEvent.setup()
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).endsWith('/operational/products') && init?.method === 'POST') return json(product, 201)
    return baseline(target, init) 
  })
  mount('/operacao/produtos/novo')
  await person.type(await screen.findByLabelText('Nome do produto'), 'Produto novo')
  await person.type(screen.getByLabelText('Código ou SKU (opcional)'), 'SKU-NOVO')
  const summary = screen.getByRole('complementary', { name: 'Resumo do preço' })
  expect(summary.querySelector('.op-summary-key-values')).toBeNull()
  expect(within(summary).getByText('Preço sugerido')).toBeInTheDocument()
  expect(within(summary).queryByLabelText('Desconto planejado')).not.toBeInTheDocument()
  expect(within(summary).getByText('Quanto sobra')).toBeInTheDocument()
  const productForm = screen.getByLabelText('Nome do produto').closest('form')
  expect(productForm).toHaveProperty('noValidate', true)
  expect(screen.getByRole('button', { name: /Etapa 1: Identificação do produto, atual/ })).toHaveAttribute('aria-current', 'step')
  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  await waitFor(() => expect(screen.getByRole('button', { name: /Etapa 2: Materiais utilizados, atual/ })).toBeInTheDocument())
  await waitFor(() => expect(screen.getByRole('button', { name: 'Cadastrar material' })).toBeInTheDocument())
  const trigger = screen.getByRole('button', { name: 'Cadastrar material' })
  await waitFor(() => expect(trigger).toBeEnabled())
  await person.click(trigger)
  const drawer = screen.getByRole('dialog', { name: 'Novo material' })
  expect(within(drawer).getByText('Informe valor, quantidade e unidade para visualizar a relação.')).toBeInTheDocument()
  await person.type(within(drawer).getByLabelText('Nome do material'), 'Resina')
  await person.type(within(drawer).getByLabelText('Valor pago'), '70')
  await person.type(within(drawer).getByLabelText('Quantidade inclusa nesse valor'), '1')
  await person.selectOptions(within(drawer).getByLabelText('Unidade de medida'), 'kg')
  expect(within(drawer).getByRole('status')).toHaveTextContent('Você paga R$ 70,00 por 1 kg.')
  await person.click(within(drawer).getByRole('button', { name: 'Salvar e adicionar' }))
  await screen.findByText('Material salvo e adicionado ao produto.')
  expect(trigger).toHaveFocus()
  expect(screen.queryByRole('option', { name: 'Metro (m)' })).not.toBeInTheDocument()
  await person.selectOptions(screen.getByLabelText(/^Unidade de consumo/), 'g')
  expect(screen.getByLabelText(/^Quantidade utilizada/)).toHaveValue('')
  await person.type(screen.getByLabelText(/^Quantidade utilizada/), '125')
  await waitFor(() => expect(fetchMock.mock.calls.some(([path, options]) =>
    String(path).endsWith('/operational/products/preview') && JSON.parse(String(options?.body)).materials?.[0]?.unit_code === 'g'
    && JSON.parse(String(options?.body)).materials?.[0]?.quantity === '125')).toBe(true))
  expect(await screen.findByText('Subtotal')).toBeInTheDocument()
  expect(screen.getAllByText('R$ 8,75').length).toBeGreaterThan(0)
  await person.click(screen.getByRole('button', { name: /Etapa 1: Identificação do produto, concluída/ }))
  expect(screen.getByLabelText('Nome do produto')).toHaveValue('Produto novo')
  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  expect(screen.getByLabelText(/^Quantidade utilizada/)).toHaveValue('125')
  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  await person.click(screen.getByRole('button', { name: 'Não tenho custos de produção' }))
  await person.click(screen.getByRole('button', { name: 'Selecionar regra de preço' }))
  await person.click(await screen.findByRole('button', { name: /^Acréscimo de 25%/ }))
  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  expect(screen.getByText('SKU-NOVO')).toBeVisible()
  expect(screen.getByText('Subtotal de materiais')).toBeVisible()
  expect(screen.getByText('Subtotal de produção')).toBeVisible()
  expect(screen.getByText('Custo total do produto')).toBeVisible()
  expect(within(summary).getByText('Total')).toBeInTheDocument()
  await person.click(screen.getByRole('button', { name: 'Salvar produto' }))
  expect(await screen.findByText('Produto cadastrado com sucesso.')).toBeInTheDocument()
  const calls = fetchMock.mock.calls.filter(([path, options]) => String(path).endsWith('/operational/products') && options?.method === 'POST')
  expect(calls).toHaveLength(1)
  expect(JSON.parse(String(calls[0][1]?.body))).toEqual({ name: 'Produto novo', sku: 'SKU-NOVO', description: null, pricing_rule_id: 'r1',
    materials: [{ material_id: 'm1', quantity: '125', unit_code: 'g' }], production_stages: [] })
})

it('valida SKU antes de avançar e mantém o erro junto ao campo', async () => {
  const person = userEvent.setup()
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).includes('/operational/products/sku-availability?')) return json({ available: false })
    return baseline(target, init)
  })
  mount('/operacao/produtos/novo')
  await person.type(await screen.findByLabelText('Nome do produto'), 'Produto novo')
  await person.type(screen.getByLabelText('Código ou SKU (opcional)'), 'SKU-OCUPADO')
  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  expect(await screen.findByText('Este SKU já está em uso por outro produto ativo.')).toBeVisible()
  expect(screen.getByLabelText('Nome do produto')).toBeVisible()
  await waitFor(() => expect(screen.getByLabelText('Código ou SKU (opcional)')).toHaveFocus())
  expect(screen.queryByText('O que você utiliza neste produto?')).not.toBeInTheDocument()
})

it('identifica dependências arquivadas antes de oferecer restauração', async () => {
  const person = userEvent.setup()
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).includes('/operational/products?archived=true')) return json(page([{ ...product, archived_at: '2026-01-01T00:00:00Z', total_cost: '8.75', reference_price: '10.94' }]))
    if (String(target).includes('/dependencies/archived_product/p1')) return json({ total: 1, items: [
      { id: 'm1', name: 'Resina arquivada', type_name: 'Material', state: 'Arquivado' },
    ] })
    return baseline(target, init)
  })
  mount('/operacao/produtos?archived=true')
  await person.click(await screen.findByRole('button', { name: 'Mais ações para Peça artesanal' }))
  await person.click(screen.getByRole('button', { name: 'Restaurar produto', hidden: true }))
  const dialog = await screen.findByRole('dialog', { name: 'Restaurar produto' })
  expect(within(dialog).getByText('Resina arquivada')).toBeVisible()
  expect(within(dialog).getByText('Material · Arquivado')).toBeVisible()
  expect(within(dialog).getByRole('link', { name: 'Editar produto' })).toBeVisible()
  expect(within(dialog).queryByRole('button', { name: 'Restaurar' })).not.toBeInTheDocument()
})

it('mantém a lista anterior visível durante a troca para produtos arquivados', async () => {
  const person = userEvent.setup()
  let finish!: (response: Response) => void
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).includes('/operational/products?') && String(target).includes('archived=true')) {
      return new Promise<Response>(resolve => { finish = resolve })
    }
    return baseline(target, init)
  })
  mount('/operacao/produtos')
  expect(await screen.findByText('Você ainda não cadastrou nenhum produto.')).toBeInTheDocument()

  await person.click(screen.getByRole('button', { name: 'Arquivados' }))
  expect(screen.getByRole('status')).toHaveTextContent('A lista anterior permanece visível enquanto os produtos são atualizados.')
  expect(screen.getByText('Atualizando a lista de produtos...')).toBeInTheDocument()
  expect(screen.queryByText('Nenhum produto arquivado.')).not.toBeInTheDocument()

  await act(async () => finish(json(page([]))))
  expect(screen.getByText('Nenhum produto arquivado.')).toBeInTheDocument()
})

it('abre a edição com etapas acessíveis e carrega a prévia de custos do backend', async () => {
  const person = userEvent.setup()
  fetchMock.mockImplementation(async (target, init) => String(target).endsWith('/operational/products/preview') && init?.method === 'POST'
    ? json({ ...preview, estimated_gain: '-0.24' }) : baseline(target, init))
  mount('/operacao/produtos/p1')
  expect(await screen.findByRole('heading', { name: 'Editar produto' })).toBeVisible()
  const summary = screen.getByRole('complementary', { name: 'Resumo do preço' })
  const reviewStep = await screen.findByRole('button', { name: /Etapa 5: Conferir produto, concluída/ })
  expect(reviewStep).toBeEnabled()
  await waitFor(() => expect(fetchMock.mock.calls.some(([path, options]) =>
    String(path).endsWith('/operational/products/preview') && options?.method === 'POST'
      && JSON.parse(String(options.body)).product_id === 'p1')).toBe(true))
  await person.click(reviewStep)
  expect(await screen.findByRole('heading', { name: 'Conferir produto' })).toBeVisible()
  expect(screen.getByText('Código ou SKU')).toBeVisible()
  expect(screen.getAllByText('R$ 8,75').length).toBeGreaterThan(0)
  expect(summary.querySelector('.op-summary-gain dd')).toHaveClass('op-loss')
  expect(summary.querySelector('.op-summary-gain dd')).toHaveTextContent(/-R\$\s?0,24/)
  await person.click(screen.getByRole('button', { name: /Etapa 2: Materiais utilizados, concluída/ }))
  const quantity = screen.getByLabelText(/^Quantidade utilizada/)
  await person.clear(quantity)
  expect(screen.getByRole('button', { name: /Etapa 1: Identificação do produto, concluída/ })).toHaveClass('op-step-complete')
  expect(screen.getByRole('button', { name: /Etapa 3: Custos de produção, concluída/ })).not.toBeDisabled()
  await person.type(quantity, '125')
  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  expect(await screen.findByRole('heading', { name: 'Custos de produção' })).toBeVisible()
})

it('apresenta ganho positivo e resultado zero com as cores correspondentes', async () => {
  fetchMock.mockImplementation(async (target, init) => String(target).endsWith('/operational/products/preview') && init?.method === 'POST'
    ? json({ ...preview, estimated_gain: '0.24' }) : baseline(target, init))
  const positive = mount('/operacao/produtos/p1')
  const positiveSummary = await screen.findByRole('complementary', { name: 'Resumo do preço' })
  await waitFor(() => expect(positiveSummary.querySelector('.op-summary-gain dd')).toHaveClass('op-gain'))
  positive.unmount()

  fetchMock.mockImplementation(async (target, init) => String(target).endsWith('/operational/products/preview') && init?.method === 'POST'
    ? json({ ...preview, estimated_gain: '0.00' }) : baseline(target, init))
  mount('/operacao/produtos/p1')
  const zeroSummary = await screen.findByRole('complementary', { name: 'Resumo do preço' })
  await waitFor(() => expect(zeroSummary.querySelector('.op-summary-gain dd')).toHaveClass('op-neutral'))
})

it('seleciona materiais e etapas no popover sem duplicidade e fecha com Escape ou conclusao', async () => {
  const person = userEvent.setup()
  const materials = [material, { ...material, id: 'm2', name: 'Pigmento' }, ...Array.from({ length: 19 }, (_, index) => ({
    ...material, id: 'm' + (index + 3), name: 'Material ' + (index + 3),
  }))]
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).includes('/operational/materials?')) {
      const query = new URL(String(target), 'http://localhost').searchParams
      const search = (query.get('search') ?? '').toLocaleLowerCase()
      const filtered = materials.filter(row => row.name.toLocaleLowerCase().includes(search))
      const pageNumber = Number(query.get('page') ?? 1)
      const pageSize = Number(query.get('page_size') ?? 20)
      const start = (pageNumber - 1) * pageSize
      return json({ items: filtered.slice(start, start + pageSize), total: filtered.length, page: pageNumber, page_size: pageSize,
        total_pages: Math.ceil(filtered.length / pageSize), has_previous: pageNumber > 1, has_next: start + pageSize < filtered.length })
    }
    return baseline(target, init)
  })
  mount('/operacao/produtos/novo')
  await person.type(await screen.findByLabelText('Nome do produto'), 'Produto com seleções')
  await person.click(screen.getByRole('button', { name: 'Continuar' }))

  const materialToggle = screen.getByRole('button', { name: 'Buscar e adicionar material' })
  vi.spyOn(materialToggle, 'getBoundingClientRect').mockReturnValue(new DOMRect(120, 180, 220, 40))
  await person.click(materialToggle)
  const materialPicker = await screen.findByRole('region', { name: 'Materiais dispon\u00edveis' })
  await waitFor(() => expect(within(materialPicker).getByLabelText('Buscar pelo nome')).toHaveFocus())
  await person.click(within(materialPicker).getByRole('button', { name: /Resina/ }))
  expect(within(materialPicker).getByRole('button', { name: /Resina/ })).toBeDisabled()
  expect(within(materialPicker).getByRole('button', { name: /Resina/ })).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByRole('rowheader', { name: 'Resina' })).toBeVisible()
  await person.click(within(materialPicker).getByRole('button', { name: /Pigmento/ }))
  expect(screen.getByRole('rowheader', { name: 'Pigmento' })).toBeVisible()
  expect(within(materialPicker).getByRole('button', { name: /Pigmento/ })).toBeDisabled()
  await person.click(within(materialPicker).getByRole('button', { name: /Próxima página/ }))
  await person.click(await within(materialPicker).findByRole('button', { name: /Material 21/ }))
  expect(screen.getByRole('rowheader', { name: 'Material 21' })).toBeVisible()
  const materialSearch = within(materialPicker).getByLabelText('Buscar pelo nome')
  await person.type(materialSearch, 'Resina')
  await person.click(within(materialPicker).getByRole('button', { name: 'Buscar' }))
  expect(await within(materialPicker).findByRole('button', { name: /Resina/ })).toBeDisabled()
  await person.click(within(materialPicker).getByRole('button', { name: 'Concluir seleção' }))
  await waitFor(() => expect(screen.queryByRole('region', { name: 'Materiais dispon\u00edveis' })).not.toBeInTheDocument())
  expect(materialToggle).toHaveFocus()

  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  const stageToggle = screen.getByRole('button', { name: 'Buscar e adicionar etapa' })
  await person.click(stageToggle)
  const stagePicker = await screen.findByRole('region', { name: 'Etapas de produ\u00e7\u00e3o dispon\u00edveis' })
  await person.click(within(stagePicker).getByRole('button', { name: /Corte/ }))
  expect(screen.getByRole('rowheader', { name: 'Corte' })).toBeVisible()
  expect(stagePicker).toBeInTheDocument()
  await person.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('region', { name: 'Etapas de produ\u00e7\u00e3o dispon\u00edveis' })).not.toBeInTheDocument())
  expect(stageToggle).toHaveFocus()
  await person.click(stageToggle)
  await screen.findByRole('region', { name: 'Etapas de produ\u00e7\u00e3o dispon\u00edveis' })
  await person.click(screen.getByRole('heading', { name: 'Custos de produ\u00e7\u00e3o' }))
  await waitFor(() => expect(screen.queryByRole('region', { name: 'Etapas de produ\u00e7\u00e3o dispon\u00edveis' })).not.toBeInTheDocument())
})
it('mostra a mensagem no campo inválido sem tooltip nativo e bloqueia o avanço', async () => {
  const person = userEvent.setup()
  mount('/operacao/produtos/novo')
  const name = await screen.findByLabelText('Nome do produto')
  const errorSlot = name.parentElement?.querySelector('.op-field-error')
  expect(errorSlot).toHaveAttribute('aria-hidden', 'true')
  expect(errorSlot?.textContent).toBe('\u00a0')
  expect(name.closest('form')).toHaveProperty('noValidate', true)
  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  expect(await screen.findByText('Informe o nome do produto.')).toBeVisible()
  expect(errorSlot).toHaveTextContent('Informe o nome do produto.')
  expect(errorSlot).toHaveAttribute('aria-hidden', 'false')
  await waitFor(() => expect(name).toHaveFocus())
  expect(screen.getByRole('button', { name: 'Continuar' })).toBeVisible()
  expect(fetchMock.mock.calls.some(([path, options]) => String(path).endsWith('/operational/products') && options?.method === 'POST')).toBe(false)
})

it('usa o motivo da prévia para explicar a indisponibilidade de preço', async () => {
  const person = userEvent.setup()
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).endsWith('/operational/products/preview') && init?.method === 'POST') return json({
      ...preview, reason: 'Perfil de taxas do TikTok Shop não configurado.',
    })
    return baseline(target, init)
  })
  mount('/operacao/produtos/novo')
  await person.type(await screen.findByLabelText('Nome do produto'), 'Produto sem preço')
  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  await person.click(screen.getByRole('button', { name: 'Não tenho custos de produção' }))
  expect(await screen.findByText('Configure as taxas da sua loja para calcular o preço deste produto.')).toBeVisible()
  expect(screen.queryByText('Configure as taxas da sua loja para calcular o ganho estimado por venda.')).not.toBeInTheDocument()
  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  await person.click(screen.getByRole('button', { name: 'Salvar produto' }))
  expect(await screen.findByText('Produto cadastrado com sucesso.')).toBeVisible()
  expect(fetchMock.mock.calls.some(([path, options]) => String(path).endsWith('/operational/products') && options?.method === 'POST')).toBe(true)
})

it('mantém a composição ao duplicar, limpa o SKU e protege a saída', async () => {
  const person = userEvent.setup()
  mount('/operacao/produtos/novo?duplicar=p1')
  expect(await screen.findByLabelText('Nome do produto')).toHaveValue(product.name)
  expect(screen.getByLabelText('Código ou SKU (opcional)')).toHaveValue('')
  await person.type(screen.getByLabelText('Código ou SKU (opcional)'), 'COPIA')
  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  await waitFor(() => expect(screen.getByLabelText(/^Quantidade utilizada/)).toBeInTheDocument())
  expect(screen.getByLabelText(/^Quantidade utilizada/)).toHaveValue('125')
  expect(screen.getByLabelText(/^Unidade de consumo/)).toHaveValue('g')
  await person.click(screen.getByRole('link', { name: 'Cancelar' }))
  const confirmation = await screen.findByRole('dialog', { name: 'Alterações não salvas' })
  await person.click(within(confirmation).getByRole('button', { name: 'Continuar editando' }))
  expect(screen.getByLabelText(/^Quantidade utilizada/)).toHaveValue('125')
  await person.click(screen.getByRole('link', { name: 'Cancelar' }))
  await person.click(within(screen.getByRole('dialog', { name: 'Alterações não salvas' })).getByRole('button', { name: 'Sair sem salvar' }))
  expect(await screen.findByRole('heading', { name: 'Meus produtos' })).toBeInTheDocument()
  expect(fetchMock.mock.calls.some(([path, options]) => String(path).endsWith('/operational/products') && options?.method === 'POST')).toBe(false)
})

it('preserva o formulário e as opções ao falhar o cadastro interno', async () => {
  const person = userEvent.setup()
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).endsWith('/production-stages') && init?.method === 'POST') return json({}, 409)
    return baseline(target, init)
  })
  mount('/operacao/produtos/novo')
  await person.type(await screen.findByLabelText('Nome do produto'), 'Produto com etapa')
  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  await person.click(screen.getByRole('button', { name: 'Continuar' }))
  await person.click(screen.getByRole('button', { name: 'Cadastrar etapa de produção' }))
  const drawer = screen.getByRole('dialog', { name: 'Nova etapa de produção' })
  await person.type(within(drawer).getByLabelText('Nome da etapa'), 'Corte')
  await person.type(within(drawer).getByLabelText('Custo por unidade (R$)'), '5')
  await person.click(within(drawer).getByRole('button', { name: 'Salvar e adicionar' }))
  expect(await within(drawer).findByRole('alert')).toHaveTextContent('Já existe uma etapa')
  expect(within(drawer).getByLabelText('Nome da etapa')).toHaveValue('Corte')
  fireEvent(drawer, new Event('cancel', { cancelable: true }))
  await person.click(within(drawer).getByRole('button', { name: 'Continuar editando' }))
  expect(within(drawer).getByLabelText('Nome da etapa')).toHaveValue('Corte')
  await person.click(within(drawer).getByRole('button', { name: 'Cancelar' }))
  await person.click(within(drawer).getByRole('button', { name: 'Sair sem salvar' }))
  expect(screen.getByRole('button', { name: 'Não tenho custos de produção' })).toBeInTheDocument()
})

it('só busca ao enviar no modo econômico e usa paginação de dez itens', async () => {
  const person = userEvent.setup()
  localStorage.setItem('leafa.operational.economy.' + user.id, 'true')
  mount('/operacao/produtos')
  expect(await screen.findByText('Você ainda não cadastrou nenhum produto.')).toBeInTheDocument()
  await person.type(screen.getByLabelText('Buscar produtos'), 'Camiseta')
  expect(fetchMock.mock.calls.filter(([url]) => String(url).includes('/operational/products?'))).toHaveLength(1)
  await person.keyboard('{Enter}')
  await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => /page_size=10&search=Camiseta/.test(String(url)))).toBe(true))
  expect(await screen.findByText('Não encontramos produtos com esse nome ou código.')).toBeInTheDocument()
})

it('usa ações compactas com rótulos curtos na tabela de produtos', async () => {
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).includes('/operational/products?')) {
      return json(page([{ ...product, total_cost: '8.75', reference_price: '10.94', can_delete: true }]))
    }
    return baseline(target, init)
  })
  mount('/operacao/produtos')

  const edit = await screen.findByRole('link', { name: 'Editar' })
  const simulate = screen.getByRole('link', { name: 'Simular' })
  expect(edit).toHaveClass('op-table-action')
  expect(simulate).toHaveClass('op-table-action')
  expect(screen.queryByRole('link', { name: 'Editar produto' })).not.toBeInTheDocument()

  const trigger = screen.getByRole('button', { name: 'Mais ações para Peça artesanal' })
  expect(trigger).toHaveAttribute('aria-expanded', 'false')
  const menuId = trigger.getAttribute('aria-controls')
  expect(menuId).toBeTruthy()
  const menu = menuId ? document.getElementById(menuId) : null
  expect(menu).not.toBeNull()
  if (!menu) throw new Error('Menu de ações do produto não foi renderizado.')
  expect(menu).toHaveAttribute('popover', 'auto')
  expect(within(menu).getByRole('link', { name: 'Duplicar produto', hidden: true })).toBeInTheDocument()
  expect(within(menu).getByRole('button', { name: 'Arquivar produto', hidden: true })).toBeInTheDocument()
  expect(within(menu).queryByRole('button', { name: 'Excluir produto', hidden: true })).not.toBeInTheDocument()
})

it('remove a descrição da tabela de etapas, mantendo-a no formulário de edição', async () => {
  const describedStage = { ...stage, description: 'Corte e acabamento' }
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).includes('/operational/production-stages')) return json(page([describedStage]))
    return baseline(target, init)
  })
  const person = userEvent.setup()
  mount('/operacao/insumos')
  await person.click(await screen.findByRole('button', { name: 'Produção' }))

  expect(await screen.findByRole('columnheader', { name: 'Custo por unidade' })).toBeInTheDocument()
  expect(screen.queryByRole('columnheader', { name: 'Descrição' })).not.toBeInTheDocument()
  expect(screen.queryByText('Corte e acabamento')).not.toBeInTheDocument()
  await person.click(screen.getByRole('button', { name: 'Editar Corte' }))
  expect(screen.getByLabelText('Descrição (opcional)')).toHaveValue('Corte e acabamento')
})

it('exibe diálogo de confirmação de impacto ao alterar custo compartilhado sem salvar', async () => {
  const person = userEvent.setup()
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).includes('/dependencies/impact/material/m1')) return json({ entity_type: 'material', entity_id: 'm1', total: 2, items: [{ id: 'p1', name: 'Produto 1' }, { id: 'p2', name: 'Produto 2' }], revision: 'b'.repeat(64) })
    return baseline(target, init)
  })
  mount('/operacao/insumos')
  await person.click(await screen.findByRole('button', { name: 'Editar Resina' }))
  const drawer = screen.getByRole('dialog', { name: 'Editar material' })
  const price = within(drawer).getByLabelText('Valor pago')
  await person.clear(price)
  await person.type(price, '80')
  await person.click(within(drawer).getByRole('button', { name: 'Salvar alterações' }))
  const confirmation = await screen.findByRole('dialog', { name: 'Confirmar alteração do material' })
  await within(confirmation).findByRole('region', { name: 'Conferência do impacto' })
  expect(confirmation.querySelector('.op-impact-body p')?.textContent).toContain('2 produtos ativos')
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'PATCH')).toBe(false)
})

it('mantém o preço digitado ao voltar ao formulário do diálogo de impacto', async () => {
  const person = userEvent.setup()
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).includes('/dependencies/impact/material/m1')) return json({ entity_type: 'material', entity_id: 'm1', total: 2, items: [{ id: 'p1', name: 'Produto 1' }, { id: 'p2', name: 'Produto 2' }], revision: 'b'.repeat(64) })
    return baseline(target, init)
  })
  mount('/operacao/insumos')
  await person.click(await screen.findByRole('button', { name: 'Editar Resina' }))
  const drawer = screen.getByRole('dialog', { name: 'Editar material' })
  const price = within(drawer).getByLabelText('Valor pago')
  await person.clear(price)
  await person.type(price, '80')
  await person.click(within(drawer).getByRole('button', { name: 'Salvar alterações' }))
  const confirmation = await screen.findByRole('dialog', { name: 'Confirmar alteração do material' })
  await person.click(within(confirmation).getByRole('button', { name: 'Voltar ao formulário' }))
  const drawerEdicao = screen.getByRole('dialog', { name: 'Editar material' })
  expect(within(drawerEdicao).getByLabelText('Valor pago')).toHaveValue('80,00')
})

it('salva alteração de custo após confirmar impacto', async () => {
  const person = userEvent.setup()
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).includes('/dependencies/impact/material/m1')) return json({ entity_type: 'material', entity_id: 'm1', total: 2, items: [{ id: 'p1', name: 'Produto 1' }, { id: 'p2', name: 'Produto 2' }], revision: 'b'.repeat(64) })
    if (String(target).endsWith('/materials/m1') && init?.method === 'PATCH') return json({ ...material, purchase_cost: '80.00' })
    return baseline(target, init)
  })
  mount('/operacao/insumos')
  await person.click(await screen.findByRole('button', { name: 'Editar Resina' }))
  const drawer = screen.getByRole('dialog', { name: 'Editar material' })
  const price = within(drawer).getByLabelText('Valor pago')
  await person.clear(price)
  await person.type(price, '80')
  await person.click(within(drawer).getByRole('button', { name: 'Salvar alterações' }))
  const confirmation = await screen.findByRole('dialog', { name: 'Confirmar alteração do material' })
  await within(confirmation).findByRole('region', { name: 'Conferência do impacto' })
  await person.click(within(confirmation).getByRole('button', { name: 'Confirmar e salvar' }))
  expect(await screen.findByText('Alterações salvas.')).toBeInTheDocument()
  const update = fetchMock.mock.calls.find(([, init]) => init?.method === 'PATCH')
  expect(JSON.parse(String(update?.[1]?.body))).toMatchObject({ purchase_cost: '80', expected_impact_revision: 'b'.repeat(64) })
})

it('oculta cadastro para operador e protege entrada direta do editor', async () => {
  fetchMock.mockImplementation(async (target, init) => {
    if (String(target).endsWith('/auth/me')) return json({ ...user, role: 'operator' })
    return baseline(target, init)
  })
  const view = mount('/operacao')
  await screen.findByRole('link', { name: /Consultar preços/ })
  expect(screen.queryByRole('link', { name: /Cadastrar produto/ })).not.toBeInTheDocument()
  view.unmount()
  mount('/operacao/produtos/novo')
  expect(await screen.findByRole('heading', { name: 'Acesso restrito' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Continuar' })).not.toBeInTheDocument()
})

it('cancela consultas anteriores e ignora uma resposta tardia', async () => {
  const person = userEvent.setup()
  const requests = new Map<string, { send: (value: Response) => void; signal: AbortSignal | null | undefined }>()
  fetchMock.mockImplementation(async (target, options) => {
    const path = String(target)
    if (path.includes('/operational/delayed?')) {
      return new Promise<Response>(send => { requests.set(path.split('=').pop()!, { send, signal: options?.signal }) })
    }
    return baseline(target, options)
  })

  function Delayed() {
    const { status } = useAuth()
    const [value, select] = useState('one')
    const query = useQuery<{ label: string }>('/operational/delayed?value=' + value)
    if (status !== 'authenticated') return null
    return <><Button onClick={() => select('two')}>Atualizar</Button>{query.data && <output>{query.data.label}</output>}</>
  }
  render(<AuthProvider><Delayed /></AuthProvider>)
  await waitFor(() => expect(requests.has('one')).toBe(true))
  await person.click(screen.getByRole('button', { name: 'Atualizar' }))
  await waitFor(() => expect(requests.has('two')).toBe(true))
  expect(requests.get('one')!.signal?.aborted).toBe(true)
  await act(async () => { requests.get('two')!.send(json({ label: 'Resposta atual' })) })
  await act(async () => { requests.get('one')!.send(json({ label: 'Resposta antiga' })) })
  expect(screen.getByText('Resposta atual')).toBeInTheDocument()
  expect(screen.queryByText('Resposta antiga')).not.toBeInTheDocument()
})

it('preserva os dados da mesma consulta como desatualizados durante espera e campos inválidos', async () => {
  let finish!: (response: Response) => void
  let signal: AbortSignal | undefined
  fetchMock.mockImplementation(async (target, options) => {
    const path = String(target)
    if (!path.includes('/operational/delayed?value=')) return baseline(target, options)
    const value = path.split('=').pop()
    if (value === 'one' || value === 'three') return json({ label: 'Resposta ' + value })
    signal = options?.signal ?? undefined
    return new Promise<Response>(resolve => { finish = resolve })
  })

  function Delayed() {
    const { status } = useAuth()
    const [value, setValue] = useState('one')
    const [valid, setValid] = useState(true)
    const query = useQuery<{ label: string }>('/operational/delayed?value=' + value, undefined, valid)
    if (status !== 'authenticated') return null
    return <><Button onClick={() => setValue('two')}>Atualizar</Button>
      <Button onClick={() => setValid(false)}>Tornar inválido</Button>
      <Button onClick={() => { setValue('three'); setValid(true) }}>Corrigir</Button>
      <output data-testid="delayed-result">{query.data?.label}</output>
      <output data-testid="delayed-state">{query.stale ? 'desatualizado' : query.loading ? 'carregando' : 'atual'}</output>
    </>
  }

  const person = userEvent.setup()
  render(<AuthProvider><Delayed /></AuthProvider>)
  await waitFor(() => expect(screen.getByTestId('delayed-result')).toHaveTextContent('Resposta one'))
  await person.click(screen.getByRole('button', { name: 'Atualizar' }))
  await waitFor(() => expect(signal).toBeDefined())
  expect(screen.getByTestId('delayed-result')).toHaveTextContent('Resposta one')
  expect(screen.getByTestId('delayed-state')).toHaveTextContent('desatualizado')
  await person.click(screen.getByRole('button', { name: 'Tornar inválido' }))
  expect(signal?.aborted).toBe(true)
  expect(screen.getByTestId('delayed-result')).toHaveTextContent('Resposta one')
  expect(screen.getByTestId('delayed-state')).toHaveTextContent('desatualizado')
  await act(async () => finish(json({ label: 'Resposta antiga' })))
  expect(screen.getByTestId('delayed-result')).toHaveTextContent('Resposta one')
  await person.click(screen.getByRole('button', { name: 'Corrigir' }))
  await waitFor(() => expect(screen.getByTestId('delayed-result')).toHaveTextContent('Resposta three'))
  expect(screen.getByTestId('delayed-state')).toHaveTextContent('atual')
})
