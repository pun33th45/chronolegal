import { describe, expect, it } from 'vitest'
import { displayCaseName, judgeNames } from './caseMeta'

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

// Every judges value the API returned on 2026-12-04, verbatim: GET /cases (the six public
// judgments) and GET /search/filters (raw stored fragments, read from SQL without the
// backend's normaliser). See TODO_BACKEND A2 / B10.
describe('judgeNames (real API strings)', () => {
  it('cases list: removes the "Bench:" label and keeps the rest unchanged', () => {
    expect(judgeNames(['P.N. Bench: Bhagwati', 'P.N. Pathak', 'R.S. Koshal'])).toEqual(['P.N. Bhagwati', 'P.N. Pathak', 'R.S. Koshal'])
    for (const clean of [
      ['Chandramauli Kr. Prasad', 'Pinaki Chandra Ghose'],
      ['Y.K. Sabharwal', 'C.K. Thakker', 'P.K. Balasubramanyan'],
      ['Kuldip Singh', 'A.S. Anand'],
      ['M.N. Venkatachalliah', 'L.M. Sharma', 'Jagdish Saran Verma', 'K. Jayachandra Reddy', 'Agrawal'],
      ['Y.V. Chandrachud', 'Amarendra Nath Sen', 'Rangnath Misra'],
    ]) expect(judgeNames(clean)).toEqual(clean)
  })

  it('raw stored fragments: strips "(j)", "(cj)", the doubled "((cj)" and "Bench:" labels', () => {
    expect(judgeNames(['Y.V. ((cj) Bench: Chandrachud'])).toEqual(['Y.V. Chandrachud'])
    expect(judgeNames(['M.N. (j) Bench: Venkatachalliah'])).toEqual(['M.N. Venkatachalliah'])
    expect(judgeNames(['L.M. (cj) Verma'])).toEqual(['L.M. Verma'])
    expect(judgeNames(['M.N. (j) Sharma'])).toEqual(['M.N. Sharma'])
    expect(judgeNames(['Y.V. ((cj) Sen'])).toEqual(['Y.V. Sen'])
  })

  it('does not try to repair names the backend split across judges', () => {
    // "Sen, Amarendra Nath (J)" and "Misra, Rangnath" were merged before storage; only the
    // marker is removed, nothing is re-ordered or guessed.
    expect(judgeNames(['Amarendra Nath (j) Misra Rangnath'])).toEqual(['Amarendra Nath Misra Rangnath'])
    expect(judgeNames(['Agrawal'])).toEqual(['Agrawal'])
  })

  it('keeps initials, drops empties and duplicates, handles null', () => {
    expect(judgeNames(['J. Chelameswar', 'Kuldip Singh, J.', 'kuldip  singh', '', null, '  '])).toEqual(['J. Chelameswar', 'Kuldip Singh'])
    expect(judgeNames(['P.N. Bhagwati', 'P.N. Bench: Bhagwati'])).toEqual(['P.N. Bhagwati'])
    expect(judgeNames(null)).toEqual([])
    expect(judgeNames(undefined)).toEqual([])
  })
})
