// Общая подготовка юнит-тестов: матчеры jest-dom (toBeInTheDocument и др.) и очистка DOM после каждого теста.
import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

// В Node 25+ есть свой глобальный localStorage (без --localstorage-file он пустой), и jsdom свой не подставляет.
// Даём тестам обычное хранилище в памяти.
if (typeof globalThis.localStorage?.clear !== 'function') {
  class MemoryStorage {
    #data = new Map()
    get length() {
      return this.#data.size
    }
    key(i) {
      return [...this.#data.keys()][i] ?? null
    }
    getItem(k) {
      return this.#data.has(k) ? this.#data.get(k) : null
    }
    setItem(k, v) {
      this.#data.set(k, String(v))
    }
    removeItem(k) {
      this.#data.delete(k)
    }
    clear() {
      this.#data.clear()
    }
  }
  for (const name of ['localStorage', 'sessionStorage']) {
    Object.defineProperty(globalThis, name, { value: new MemoryStorage(), configurable: true, writable: true })
  }
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  localStorage.clear()
})
