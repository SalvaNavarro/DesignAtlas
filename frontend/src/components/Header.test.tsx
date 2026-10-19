import { render, screen, cleanup } from '@testing-library/react'
import { afterEach, expect, test } from 'vitest'
import { Header } from './Header'

afterEach(cleanup)

test('default header shows Design Atlas with one home link', () => {
  render(<Header />)
  expect(screen.getByRole('link', { name: 'Navigate to Design Atlas homepage' }).getAttribute('href')).toBe('/')
  expect(screen.getAllByRole('link')).toHaveLength(1)
  expect(document.querySelector('header img')).toBeNull()
})
