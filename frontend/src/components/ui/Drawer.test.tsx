// @vitest-environment jsdom
// Regression (REVIEW_FINDINGS X1): the Drawer has no Dialog.Trigger, so Radix returned
// focus to <body> on close. Focus must go back to the control that opened it.
// Radix restores focus in a setTimeout after unmount, hence waitFor.
import { useState } from 'react'
import { afterEach, describe, expect, it } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Drawer } from './Drawer'

afterEach(cleanup)

function Harness({ modal = true }: { modal?: boolean }) {
  const [open, setOpen] = useState<string | null>(null)
  return (
    <>
      <button onClick={() => setOpen('a')}>Open A</button>
      <button onClick={() => setOpen('b')}>Open B</button>
      <Drawer open={!!open} onClose={() => setOpen(null)} title={`Details ${open}`} modal={modal}>
        <p>body</p>
      </Drawer>
    </>
  )
}

const press = (name: string) => {
  const b = screen.getByRole('button', { name })
  b.focus()
  fireEvent.click(b)
}

describe('Drawer focus return', () => {
  it('modal: Escape and Close return focus to the button that opened it', async () => {
    render(<Harness />)
    press('Open A')
    const dialog = await screen.findByRole('dialog')
    expect(dialog.contains(document.activeElement)).toBe(true)
    await act(async () => { fireEvent.keyDown(dialog, { key: 'Escape' }) })
    await waitFor(() => expect(document.activeElement?.textContent).toBe('Open A'))

    press('Open B')
    await act(async () => { fireEvent.click(await screen.findByRole('button', { name: 'Close panel' })) })
    await waitFor(() => expect(document.activeElement?.textContent).toBe('Open B'))
  })

  it('non-modal: focus returns to the last control used outside the panel', async () => {
    render(<Harness modal={false} />)
    press('Open A')
    await screen.findByRole('dialog', { name: 'Details a' })
    press('Open B') // the user moves on to another item while the panel stays open
    await screen.findByRole('dialog', { name: 'Details b' })
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Close panel' })) })
    await waitFor(() => expect(document.activeElement?.textContent).toBe('Open B'))
  })
})
