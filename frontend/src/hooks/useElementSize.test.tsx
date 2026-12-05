// @vitest-environment jsdom
// Regression (REVIEW_FINDINGS T5): the timeline / graph measure their wrapper; when the
// view shows an empty state and then the plot again, the new wrapper must be measured.
import { useRef, useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useElementWidth } from './useElementSize'

afterEach(() => { cleanup(); vi.restoreAllMocks() })

function View() {
  const ref = useRef<HTMLDivElement>(null)
  const [empty, setEmpty] = useState(true)
  const w = useElementWidth(ref)
  return (
    <>
      <button onClick={() => setEmpty((e) => !e)}>toggle</button>
      <output>{w}</output>
      {empty ? <p>No dated events</p> : <div ref={ref}>plot</div>}
    </>
  )
}

describe('useElementWidth', () => {
  it('measures an element that mounts after an empty state', () => {
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({ width: 360 } as DOMRect)
    render(<View />)
    expect(screen.getByRole('status').textContent).toBe('900') // fallback: nothing to measure yet
    act(() => { fireEvent.click(screen.getByRole('button')) })
    expect(screen.getByRole('status').textContent).toBe('360')
  })
})
