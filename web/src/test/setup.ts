import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// without vitest globals, Testing Library cannot clean up on its own: unmount after each test
afterEach(() => cleanup())
