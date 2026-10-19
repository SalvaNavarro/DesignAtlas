import { afterEach, vi } from 'vitest'
import { cleanup } from '@testing-library/react'

afterEach(() => {
  cleanup()
  if (typeof sessionStorage.clear === 'function') {
    sessionStorage.clear()
  }
  if (typeof localStorage.clear === 'function') {
    localStorage.clear()
  }
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})
