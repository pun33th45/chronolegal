import { describe, expect, it } from 'vitest'
import { createSseParser } from './sse'

const enc = new TextEncoder()
const event = (obj: unknown) => `data: ${JSON.stringify(obj)}\n\n`

describe('createSseParser', () => {
  it('returns each complete event once', () => {
    const p = createSseParser()
    const out = p.push(enc.encode(event({ type: 'text', content: 'a' }) + event({ type: 'done', conversation_id: 'c1' })))
    expect(out.map((s) => JSON.parse(s))).toEqual([{ type: 'text', content: 'a' }, { type: 'done', conversation_id: 'c1' }])
    expect(p.end()).toEqual([])
  })

  it('keeps an event that is split across network reads (the old parser dropped it)', () => {
    const p = createSseParser()
    const done = event({ type: 'done', conversation_id: '11111111-2222-3333-4444-555555555555' })
    const bytes = enc.encode(done)
    expect(p.push(bytes.slice(0, 20))).toEqual([])
    expect(p.push(bytes.slice(20)).map((s) => JSON.parse(s))).toEqual([
      { type: 'done', conversation_id: '11111111-2222-3333-4444-555555555555' },
    ])
  })

  it('decodes a multibyte character split between reads', () => {
    const p = createSseParser()
    const bytes = enc.encode(event({ type: 'text', content: 'fine of ₹20,000 — धारा 41' }))
    const cut = bytes.indexOf(0xe2) + 1 // inside the 3-byte "₹"
    const out = [...p.push(bytes.slice(0, cut)), ...p.push(bytes.slice(cut))]
    expect(JSON.parse(out[0]).content).toBe('fine of ₹20,000 — धारा 41')
  })

  it('flushes a final event without a trailing blank line, and ignores non-data lines', () => {
    const p = createSseParser()
    expect(p.push(enc.encode(': keep-alive\n\n'))).toEqual([])
    expect(p.push(enc.encode('data: {"type":"done"}'))).toEqual([])
    expect(p.end()).toEqual(['{"type":"done"}'])
  })

  it('handles CRLF line endings', () => {
    const p = createSseParser()
    expect(p.push(enc.encode('data: {"type":"text"}\r\n\r\n'))).toEqual(['{"type":"text"}'])
  })
})
