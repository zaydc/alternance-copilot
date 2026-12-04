import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// Sans l'option `globals` de Vitest, Testing Library ne démonte pas seul les composants entre deux tests
afterEach(() => {
  cleanup()
})
