import { describe, expect, it } from 'vitest'
import { highlightSegments, queryTerms, snippetWindow } from './searchSnippet'

describe('search snippets', () => {
  it('keeps meaningful query words and drops stopwords', () => {
    expect(queryTerms('What is the compensation for illegal detention under Article 21?')).toEqual([
      'compensation', 'illegal', 'detention', 'article', '21',
    ])
  })

  it('marks words that start with a query term, case-insensitively', () => {
    const segs = highlightSegments('He was detained illegally; Illegal detention.', ['illegal', 'detention'])
    expect(segs.filter((s) => s.match).map((s) => s.text)).toEqual(['illegally', 'Illegal', 'detention'])
    expect(segs.map((s) => s.text).join('')).toBe('He was detained illegally; Illegal detention.')
  })

  it('does not mark a term inside another word', () => {
    expect(highlightSegments('unarrested', ['arrest']).some((s) => s.match)).toBe(false)
  })

  it('opens the snippet where the matches are, as a verbatim slice', () => {
    const filler = 'lorem ipsum dolor sit amet '.repeat(40)
    const passage = `${filler}the petitioner sought compensation for his illegal detention in prison. ${filler}`
    const { text, clipped } = snippetWindow(passage, ['compensation', 'illegal', 'detention'], 200)
    expect(clipped).toBe(true)
    expect(text).toContain('compensation for his illegal detention')
    expect(text.startsWith('… ')).toBe(true)
    expect(text.endsWith(' …')).toBe(true)
    expect(passage.replace(/\s+/g, ' ')).toContain(text.replace(/^… /, '').replace(/ …$/, ''))
  })

  it('returns short passages whole', () => {
    expect(snippetWindow('  Short   passage. ', ['x'])).toEqual({ text: 'Short passage.', clipped: false })
  })
})
