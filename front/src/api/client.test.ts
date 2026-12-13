import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, request } from './client'

afterEach(() => vi.unstubAllGlobals())

describe('mensagens estruturadas da API', () => {
  it('mantém a mensagem operacional localizada para detalhes HTTP genéricos', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ message: 'Record not found.' }), { status: 404 })))
    await expect(request('/missing')).rejects.toMatchObject({
      message: 'Não encontramos este registro.', status: 404,
    })
  })

  it('preserva mensagens e códigos específicos de conflitos estruturados', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({
      code: 'sku_in_use', message: 'Este SKU já está em uso por outro produto ativo.',
      details: { type: 'sku_in_use' }, field_errors: [{ field: 'sku', code: 'sku_in_use' }],
    }), { status: 409 })))
    await expect(request('/products')).rejects.toMatchObject({
      message: 'Este SKU já está em uso por outro produto ativo.', code: 'sku_in_use',
    } satisfies Partial<ApiError>)
  })
})
