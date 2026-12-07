import { describe, expect, it } from 'vitest'
import { apiErrorText, errorDetailText } from './apiErrors'

describe('errorDetailText', () => {
  it('passes a string detail through', () => {
    expect(errorDetailText('Case not found')).toBe('Case not found')
  })

  it('joins the messages of a FastAPI validation (422) detail list', () => {
    expect(errorDetailText([
      { loc: ['body', 'query'], msg: 'String should have at least 3 characters' },
      { loc: ['body', 'top_k'], msg: 'Input should be less than or equal to 50' },
    ])).toBe('String should have at least 3 characters; Input should be less than or equal to 50')
  })

  it('returns null when there is nothing readable', () => {
    for (const v of [undefined, null, '', '   ', [], [{}], { detail: 'x' }, 42]) expect(errorDetailText(v)).toBeNull()
  })
})

describe('apiErrorText', () => {
  it('reads detail from an axios-style error', () => {
    expect(apiErrorText({ response: { data: { detail: [{ msg: 'Too short' }] } } })).toBe('Too short')
    expect(apiErrorText(new Error('network'))).toBeNull()
  })
})
