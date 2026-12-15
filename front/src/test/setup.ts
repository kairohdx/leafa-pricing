import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// jsdom não implementa <dialog> nativamente. Polyfill HTMLDialogElement para que
// componentes que usam <dialog> funcionem nos testes.
if (typeof HTMLDialogElement === 'undefined') {
  class HTMLDialogElementPolyfill extends HTMLElement {
    showModal() { this.setAttribute('open', '') }
    close() { this.removeAttribute('open') }
  }
  Object.defineProperty(globalThis, 'HTMLDialogElement', { value: HTMLDialogElementPolyfill, configurable: true })
} else if (!HTMLDialogElement.prototype.showModal) {
  Object.defineProperties(HTMLDialogElement.prototype, {
    showModal: { value(this: HTMLDialogElement) { this.setAttribute('open', '') }, configurable: true },
    close: { value(this: HTMLDialogElement) { this.removeAttribute('open') }, configurable: true },
  })
}

// Garante que document esteja disponível como global (user-event v14 lê de globalThis.document)
if (typeof globalThis.document === 'undefined' && typeof document !== 'undefined') {
  Object.defineProperty(globalThis, 'document', { value: document, configurable: true })
}

// jsdom não dispensa requestAnimationFrame automaticamente. Componentes que usam
// rAF para focar campos (ex.: validação de SKU) precisam dele para funcionar nos testes.
globalThis.requestAnimationFrame = (cb: FrameRequestCallback): number =>
  setTimeout(cb, 0) as unknown as number

afterEach(() => { cleanup(); sessionStorage.clear() })
