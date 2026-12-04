// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import api, { parseTimelineIncomplete, timelineApi } from './api'

afterEach(() => vi.restoreAllMocks())

describe('parseTimelineIncomplete (X-Timeline-Incomplete header)', () => {
  it('reads "<failed>/<total>"', () => {
    expect(parseTimelineIncomplete('1/10')).toEqual({ failed: 1, total: 10 })
    expect(parseTimelineIncomplete(' 3 / 12 ')).toEqual({ failed: 3, total: 12 })
  })

  it('treats a missing, malformed or zero value as complete', () => {
    for (const v of [undefined, null, '', 'abc', '0/10', '5/2', '1/', 7]) {
      expect(parseTimelineIncomplete(v)).toBeNull()
    }
  })
})

describe('timelineApi.get', () => {
  const EVENTS = [{ date: '1982-10-16', event: 'Acquitted', description: null }]

  it('returns the events and the partial flag from the response header', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({ data: EVENTS, headers: { 'x-timeline-incomplete': '1/10' } })
    expect(await timelineApi.get('c1')).toEqual({ events: EVENTS, incomplete: { failed: 1, total: 10 } })
    expect(api.get).toHaveBeenCalledWith('/timeline/c1')
  })

  it('reports a complete timeline when the header is absent', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({ data: EVENTS, headers: {} })
    expect(await timelineApi.get('c1')).toEqual({ events: EVENTS, incomplete: null })
  })
})
