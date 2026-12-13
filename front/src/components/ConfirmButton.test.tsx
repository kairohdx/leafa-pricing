import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import { ConfirmButton } from './ConfirmButton'

describe('ConfirmButton dependency feedback', () => {
  it('shows the active products and paged-list link returned by the server', async () => {
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value() {
      this.setAttribute('open', '')
    } })
    const onConfirm = vi.fn().mockRejectedValue(new ApiError(409, [], undefined, 'Há produtos vinculados.', {
      type: 'active_product_dependencies', total: 4, entity_type: 'material', entity_id: 'material-id',
      items: [{ id: 'p1', name: 'Produto exemplo', href: '/produtos/p1' }],
    }))
    render(<ConfirmButton label="Arquivar" title="Arquivar material?" description="Descrição" onConfirm={onConfirm} />)
    fireEvent.click(screen.getByRole('button', { name: 'Arquivar' }))
    fireEvent.click(screen.getAllByRole('button', { name: 'Arquivar' }).at(-1)!)
    await waitFor(() => expect(screen.getByText('4 produtos ativos usam este cadastro.')).toBeInTheDocument())
    expect(screen.getByRole('link', { name: 'Produto exemplo' })).toHaveAttribute('href', '/produtos/p1')
    expect(screen.getByRole('link', { name: 'Ver produtos relacionados' })).toHaveAttribute('href', '/dependencias/material/material-id')
  })
})
