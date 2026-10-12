// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { ChatFab } from './ChatFab'

const at = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <ChatFab />
    </MemoryRouter>,
  )

afterEach(cleanup)

describe('ChatFab', () => {
  it('links to Legal AI Chat with an accessible name', () => {
    at('/dashboard')
    const link = screen.getByRole('link', { name: 'Open Legal AI Chat' })
    expect(link.getAttribute('href')).toBe('/chat')
    expect(link.tabIndex).not.toBe(-1)
  })

  it.each(['/chat', '/chat/abc-123'])('is hidden on the chat page (%s)', (path) => {
    at(path)
    expect(screen.queryByRole('link', { name: 'Open Legal AI Chat' })).toBeNull()
  })

  it.each(['/search', '/knowledge-base', '/chatbot-guide'])('is shown on %s', (path) => {
    at(path)
    expect(screen.getByRole('link', { name: 'Open Legal AI Chat' })).toBeTruthy()
  })
})
