import { describe, expect, it } from 'vitest'
import { normalizeCitationMarkers } from './citations'

describe('normalizeCitationMarkers', () => {
  it('turns the 【n】 form into [n] and keeps numbering', () => {
    expect(normalizeCitationMarkers('held so【1】【4】.')).toBe('held so[1][4].')
    expect(normalizeCitationMarkers('both【2, 5】 and 【3†L10-L15】')).toBe('both[2, 5] and [3]')
    expect(normalizeCitationMarkers('full width【1，2】')).toBe('full width[1, 2]')
  })
  it('leaves bracket markers and law-report citations alone', () => {
    expect(normalizeCitationMarkers('see [2] and [1994] 3 SCR 1')).toBe('see [2] and [1994] 3 SCR 1')
    expect(normalizeCitationMarkers('')).toBe('')
  })
})
