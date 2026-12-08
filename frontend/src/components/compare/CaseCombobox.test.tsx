// @vitest-environment jsdom
// Compare's judgment picker: an ARIA combobox that filters by name, court,
// year or judge, is fully keyboard-operable, and won't pick the judgment
// already chosen on the other side.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { useState } from 'react'
import type { LegalCaseSummary } from '@/types'
import { CaseCombobox } from './CaseCombobox'

const kase = (case_id: string, case_name: string, court: string, date: string, judges: string[]) =>
  ({
    id: case_id, case_id, case_name, court, judges, judgment_date: date, acts: null, decision_type: null,
    summary: null, citation_count: 0, chunk_count: 12, is_embedded: true, source_file: null, created_at: '2026-10-11T00:00:00Z',
  }) as LegalCaseSummary
const CASES = [
  kase('a', 'Rudul Sah v. State of Bihar', 'Supreme Court of India', '1983-08-01', ['Y.V. Chandrachud']),
  kase('b', 'D.K. Basu v. State of West Bengal', 'Supreme Court of India', '1996-12-18', ['Kuldip Singh', 'A.S. Anand']),
  kase('c', 'Arnesh Kumar v. State of Bihar', 'Supreme Court of India', '2014-07-02', ['C.K. Prasad']),
]

function Harness({ exclude, onChange }: { exclude?: string; onChange?: (v: string) => void }) {
  const [value, setValue] = useState('')
  return (
    <CaseCombobox
      label="Case A"
      value={value}
      exclude={exclude}
      cases={CASES}
      onChange={(v) => {
        setValue(v)
        onChange?.(v)
      }}
    />
  )
}

afterEach(cleanup)

describe('CaseCombobox', () => {
  it('is a labelled combobox, closed until used', () => {
    render(<Harness />)
    const input = screen.getByRole('combobox', { name: 'Case A' })
    expect(input.getAttribute('aria-expanded')).toBe('false')
    expect(screen.queryByRole('listbox')).toBeNull()
  })

  it('filters by name, year and judge as you type', () => {
    render(<Harness />)
    const input = screen.getByRole('combobox', { name: 'Case A' })
    fireEvent.change(input, { target: { value: 'bihar' } })
    expect(within(screen.getByRole('listbox')).getAllByRole('option')).toHaveLength(2)
    fireEvent.change(input, { target: { value: '1996' } })
    expect(within(screen.getByRole('listbox')).getAllByRole('option').map((o) => o.textContent)).toEqual([
      expect.stringContaining('D.K. Basu'),
    ])
    fireEvent.change(input, { target: { value: 'chandrachud' } })
    expect(within(screen.getByRole('listbox')).getByRole('option').textContent).toContain('Rudul Sah')
    fireEvent.change(input, { target: { value: 'kesavananda' } })
    expect(screen.queryAllByRole('option')).toHaveLength(0)
    expect(screen.getByText(/No judgment matches/)).toBeTruthy()
  })

  it('picks with the keyboard and shows the choice', () => {
    const onChange = vi.fn()
    render(<Harness onChange={onChange} />)
    const input = screen.getByRole('combobox', { name: 'Case A' }) as HTMLInputElement
    input.focus()
    fireEvent.keyDown(input, { key: 'ArrowDown' }) // opens
    expect(input.getAttribute('aria-expanded')).toBe('true')
    fireEvent.keyDown(input, { key: 'ArrowDown' }) // second option
    const active = input.getAttribute('aria-activedescendant')
    expect(document.getElementById(active!)?.textContent).toContain('D.K. Basu')
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(onChange).toHaveBeenCalledWith('b')
    expect(input.getAttribute('aria-expanded')).toBe('false')
    expect(input.value).toBe('D.K. Basu v. State of West Bengal')
    expect(screen.getByRole('button', { name: 'Clear Case A' })).toBeTruthy()
  })

  it('closes on Escape without choosing', () => {
    const onChange = vi.fn()
    render(<Harness onChange={onChange} />)
    const input = screen.getByRole('combobox', { name: 'Case A' })
    fireEvent.change(input, { target: { value: 'basu' } })
    fireEvent.keyDown(input, { key: 'Escape' })
    expect(screen.queryByRole('listbox')).toBeNull()
    expect(onChange).not.toHaveBeenCalled()
  })

  it('will not pick the judgment chosen on the other side', () => {
    const onChange = vi.fn()
    render(<Harness exclude="a" onChange={onChange} />)
    const input = screen.getByRole('combobox', { name: 'Case A' })
    fireEvent.click(input)
    const rudul = screen.getAllByRole('option').find((o) => o.textContent?.includes('Rudul Sah'))!
    expect(rudul.getAttribute('aria-disabled')).toBe('true')
    fireEvent.mouseDown(rudul)
    expect(onChange).not.toHaveBeenCalled()
    fireEvent.mouseDown(screen.getAllByRole('option').find((o) => o.textContent?.includes('Arnesh'))!)
    expect(onChange).toHaveBeenCalledWith('c')
  })
})
