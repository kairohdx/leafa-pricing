import { Navigate, Route, Routes } from 'react-router-dom'
import { OperationalHome, OperationalLayout } from './OperationalLayout'
import { Pricing } from './Pricing'
import { ProductEditor, ProductList } from './Products'
import { Settings } from './Settings'
import { Supplies } from './Supplies'
import { OperationalDependencies } from './Dependencies'

export default function OperationalRoutes() {
  return <Routes>
    <Route element={<OperationalLayout />}>
      <Route index element={<OperationalHome />} />
      <Route path="produtos" element={<ProductList />} />
      <Route path="produtos/novo" element={<ProductEditor />} />
      <Route path="produtos/:id" element={<ProductEditor />} />
      <Route path="precificacao" element={<Pricing />} />
      <Route path="insumos" element={<Supplies />} />
      <Route path="configuracoes" element={<Settings />} />
      <Route path="dependencias/:kind/:id" element={<OperationalDependencies />} />
      <Route path="*" element={<Navigate to="/operacao" replace />} />
    </Route>
  </Routes>
}
