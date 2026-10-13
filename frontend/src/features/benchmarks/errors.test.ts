// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { describeActionError } from './api'

const res = (status: number, detail?: unknown) => ({ response: { status, data: { detail } } })

describe('describeActionError', () => {
  it('says plainly when the backend never answered, and that no run started', () => {
    const msg = describeActionError(new Error('Network Error'), 'start')
    expect(msg).toMatch(/did not respond/)
    expect(msg).toMatch(/no benchmark was started/)
    expect(msg).not.toMatch(/Unable to reach ChronoLegal/)
  })

  it("shows the backend's own reason for conflicts, access and validation", () => {
    expect(describeActionError(res(409, 'A benchmark is already running. Wait for it to finish.'), 'start')).toBe(
      'A benchmark is already running. Wait for it to finish.',
    )
    expect(describeActionError(res(403, 'Only administrators can start benchmark runs.'), 'start')).toBe(
      'Only administrators can start benchmark runs.',
    )
    expect(describeActionError(res(400, 'Unknown dataset: x'), 'start')).toBe('Unknown dataset: x')
    expect(
      describeActionError(res(422, [{ msg: 'String should have at least 1 character' }, { msg: 'bad rewrite' }]), 'start'),
    ).toBe('String should have at least 1 character; bad rewrite')
  })

  it('reports server errors with their status and error id, and expired sessions', () => {
    const msg = describeActionError(res(500, 'The benchmark could not be started because of a server error (error id ab12cd34).'), 'start')
    expect(msg).toMatch(/\(500\)/)
    expect(msg).toMatch(/error id ab12cd34/)
    expect(describeActionError(res(401, 'Not authenticated'), 'cancel')).toMatch(/session has expired/)
  })

  it('explains a missing route instead of echoing "Not Found"', () => {
    expect(describeActionError(res(404, 'Not Found'), 'start')).toMatch(/Restart it with the latest code/)
    expect(describeActionError(res(404, 'Run not found'), 'cancel')).toBe('Run not found')
  })
})
