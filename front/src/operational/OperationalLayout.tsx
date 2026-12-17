import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { ArrowRight, Boxes, ChevronRight, House, LogOut, Package, Settings, Tags } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import { errorMessage } from '../api/client'
import { Feedback } from '../components/Feedback'
import { normalizeSimulation, PreferencesContext, readPreference, usePreferences, writePreference, type Theme } from './preferences'
import { SelectInput } from './ui'
import './operational.css'

const themeKey = 'leafa.operational.theme'
const economyKey = 'leafa.operational.economy'

const entries = [
  { name: 'Início', to: '/operacao', icon: House },
  { name: 'Produtos', to: '/operacao/produtos', icon: Package },
  { name: 'Precificação', to: '/operacao/precificacao', icon: Tags },
  { name: 'Insumos', to: '/operacao/insumos', icon: Boxes },
  { name: 'Configurações', to: '/operacao/configuracoes', icon: Settings },
]

export function ThemeSelect() {
  const { theme, setTheme } = usePreferences()
  return <SelectInput label="Tema" value={theme} onChange={value => setTheme(value as Theme)}>
    <option value="light">Claro</option><option value="dark">Escuro</option><option value="system">Usar configuração do computador</option>
  </SelectInput>
}

export function OperationalLayout() {
  const { identity } = useAuth()
  return <Workspace key={identity?.user.id ?? ''} userId={identity?.user.id ?? ''} company={identity?.company.name ?? ''} isAdmin={identity?.user.role === 'admin'} />
}

function Workspace({ userId, company, isAdmin }: { userId: string; company: string; isAdmin: boolean }) {
  const { logout } = useAuth()
  const { pathname } = useLocation()
  const main = useRef<HTMLElement>(null)
  const previousPath = useRef(pathname)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function signOut() {
    if (busy) return
    setBusy(true); setError('')
    try { await logout() } catch (cause) { setError(errorMessage(cause)) } finally { setBusy(false) }
  }
  const simulationKey = 'leafa.operational.simulation.' + userId
  const performanceKey = economyKey + '.' + userId
  const appearanceKey = themeKey + '.' + userId
  const [theme, setTheme] = useState<Theme>(() => {
    const stored = readPreference(appearanceKey)
    return stored === 'light' || stored === 'dark' ? stored : 'system'
  })
  const [economy, setEconomy] = useState(() => readPreference(performanceKey) === true)
  const [simulation, setSimulation] = useState(() => normalizeSimulation(readPreference(simulationKey)))
  useEffect(() => { writePreference(appearanceKey, theme) }, [appearanceKey, theme])
  useEffect(() => { writePreference(performanceKey, economy) }, [performanceKey, economy])
  useEffect(() => { writePreference(simulationKey, simulation) }, [simulationKey, simulation])
  useEffect(() => {
    if (previousPath.current !== pathname) {
      previousPath.current = pathname
      main.current?.focus()
    }
  }, [pathname])
  return <PreferencesContext.Provider value={{ theme, setTheme, economy, setEconomy, simulation, setSimulation }}>
    <div className="op" data-theme={theme} data-economy={economy}>
      <a className="op-skip" href="#op-main">Ir para o conteúdo</a>
      <aside className="op-sidebar">
        <Link className="op-brand" to="/operacao"><span className="op-mark" aria-hidden="true">L</span><span>Leafa <strong>Pricing</strong></span></Link>
        <span className="op-company">{company}</span>
        <nav aria-label="Menu operacional">{entries.map(({ name, to, icon: Icon }) =>
          <NavLink end={to === '/operacao'} to={to} key={to}><Icon size={18} aria-hidden="true" /><span>{name}</span></NavLink>)}</nav>
        {isAdmin && <Link className="op-admin" to="/admin">Administração <ChevronRight size={16} aria-hidden="true" /></Link>}
        <button className="op-signout" onClick={signOut} disabled={busy} aria-label={busy ? 'Saindo' : 'Sair da conta'} title="Sair da conta"><LogOut size={18} aria-hidden="true" /><span>Sair da conta</span></button>
        {error && <Feedback message={`Não foi possível encerrar a sessão. ${error}`} error />}
      </aside>
      <main id="op-main" className="op-main" tabIndex={-1} ref={main}><Outlet /></main>
    </div>
  </PreferencesContext.Provider>
}

export function OperationalHome() {
  const { identity } = useAuth()
  const actions = [
    { name: 'Cadastrar produto', description: 'Informe os materiais e custos de um novo produto.', to: '/operacao/produtos/novo', icon: Package, write: true },
    { name: 'Consultar preços', description: 'Veja quanto cobrar e simule descontos.', to: '/operacao/precificacao', icon: Tags },
    { name: 'Atualizar custos', description: 'Altere o valor dos materiais e da produção.', to: '/operacao/insumos', icon: Boxes, write: true },
  ]
  return <>
    <header className="op-heading"><div><h1>O que vamos fazer hoje?</h1><p>Organize seus produtos e descubra quanto cobrar por eles.</p></div></header>
    <div className="op-home-grid">{actions.filter(action => !action.write || identity?.user.role === 'admin').map(({ name, description, to, icon: Icon }) =>
      <Link className="op-panel op-home-link" to={to} key={to}><Icon size={25} aria-hidden="true" /><div><h2>{name}</h2><p>{description}</p></div><ArrowRight size={18} aria-hidden="true" /></Link>)}</div>
  </>
}
