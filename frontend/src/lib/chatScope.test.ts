import { describe, expect, it } from 'vitest'
import { chatHref, parseCaseScope } from './chatScope'

const ID = 'upload_d3342a2c-a3b4-42c1-92e0-f5c90352da8e_631c2d20'
const parse = (href: string) => parseCaseScope(new URL(href, 'http://x').searchParams)

describe('chat scope in the URL', () => {
  it('the judgment page link carries the exact case id (and the name only as a label)', () => {
    const href = chatHref(null, { id: ID, name: 'Rudul Sah v. State of Bihar & Another' })
    expect(href.startsWith('/chat?')).toBe(true)
    expect(parse(href)).toEqual({ id: ID, name: 'Rudul Sah v. State of Bihar & Another' })
  })

  it('keeps the scope on a conversation URL', () => {
    expect(chatHref('conv-1', { id: ID, name: null })).toBe(`/chat/conv-1?case=${ID}`)
    expect(parse(chatHref('conv-1', { id: ID, name: null }))).toEqual({ id: ID, name: null })
  })

  it('no case parameter means global research', () => {
    expect(parse('/chat')).toBeNull()
    expect(parse('/chat?name=Only%20a%20name')).toBeNull() // a name alone never scopes anything
    expect(chatHref('conv-1', null)).toBe('/chat/conv-1')
  })

  it('a case id without a name is still scoped (the name is display-only)', () => {
    expect(parse(`/chat?case=${ID}`)).toEqual({ id: ID, name: null })
  })

  it.each(['', '   ', '../etc/passwd', 'a b', '{"$ne":1}', 'x'.repeat(201)])('reports a malformed case id %j', (bad) => {
    expect(parse(`/chat?case=${encodeURIComponent(bad)}`)).toEqual({ invalid: bad })
  })
})
