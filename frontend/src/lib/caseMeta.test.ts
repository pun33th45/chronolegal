import { describe, expect, it } from 'vitest'
import { displayCaseName } from './caseMeta'

describe('displayCaseName', () => {
  it('writes "vs" / "vs." / "versus" as "v."', () => {
    expect(displayCaseName('Arnesh Kumar vs  State of Bihar')).toBe('Arnesh Kumar v. State of Bihar')
    expect(displayCaseName('D.K. Basu Vs. State of West Bengal')).toBe('D.K. Basu v. State of West Bengal')
    expect(displayCaseName('A versus B')).toBe('A v. B')
  })

  it('leaves names already in "v." form, and words containing "vs", alone', () => {
    expect(displayCaseName('D.K. Basu v. State of West Bengal')).toBe('D.K. Basu v. State of West Bengal')
    expect(displayCaseName('Vsevolod v. Union of India')).toBe('Vsevolod v. Union of India')
  })

  it('still turns file names into titles', () => {
    expect(displayCaseName('dk_basu-judgment.pdf')).toBe('Dk Basu Judgment')
    expect(displayCaseName('')).toBe('Untitled judgment')
  })
})
