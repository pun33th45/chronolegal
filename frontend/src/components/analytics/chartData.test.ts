import { describe, expect, it } from 'vitest'
import { buildSearchSeries, buildTimeline, describeGraph, formatLatency, layoutGraph } from './chartData'
import type { AnalyticsInsights } from '@/types'

describe('buildTimeline', () => {
  it('shows only the years with judgments when two judgments are far apart (no giant empty axis)', () => {
    const t = buildTimeline([{ year: 1996, count: 1 }, { year: 2014, count: 1 }])
    expect(t.mode).toBe('year')
    expect(t.buckets.map((b) => b.label)).toEqual(['1996', '2014'])
  })

  it('fills gaps for a short span', () => {
    const t = buildTimeline([{ year: 2010, count: 2 }, { year: 2013, count: 1 }])
    expect(t.buckets.map((b) => [b.label, b.count])).toEqual([['2010', 2], ['2011', 0], ['2012', 0], ['2013', 1]])
  })

  it('groups a wide range with many years by decade, every decade shown', () => {
    const years = [1950, 1955, 1962, 1973, 1978, 1980, 1985, 1990, 1996, 2001, 2005, 2010, 2014, 2020]
    const t = buildTimeline(years.map((year) => ({ year, count: 1 })))
    expect(t.mode).toBe('decade')
    expect(t.buckets.map((b) => b.label)).toEqual(['1950s', '1960s', '1970s', '1980s', '1990s', '2000s', '2010s', '2020s'])
    expect(t.buckets.reduce((s, b) => s + b.count, 0)).toBe(years.length)
    expect(t.buckets[0].title).toBe('1950–1959')
  })

  it('is empty without dates', () => {
    expect(buildTimeline([]).buckets).toEqual([])
  })
})

describe('buildSearchSeries', () => {
  it('zero-fills at least 14 days so one day of activity still reads as a line', () => {
    const s = buildSearchSeries([{ day: '2026-10-12', count: 3, avg_latency_ms: 900 }], '2026-10-12')
    expect(s).toHaveLength(14)
    expect(s[s.length - 1]).toMatchObject({ count: 3, avgLatencyMs: 900 })
    expect(s.slice(0, -1).every((p) => p.count === 0)).toBe(true)
  })

  it('switches to weekly buckets over long ranges and weights latency by searches', () => {
    const s = buildSearchSeries(
      [
        { day: '2026-06-01', count: 1, avg_latency_ms: 1000 },
        { day: '2026-06-02', count: 3, avg_latency_ms: 2000 },
        { day: '2026-10-12', count: 2, avg_latency_ms: null },
      ],
      '2026-10-12',
    )
    expect(s[0].title).toMatch(/^Week of/)
    expect(s[0]).toMatchObject({ count: 4, avgLatencyMs: 1750 })
    expect(s.reduce((n, p) => n + p.count, 0)).toBe(6)
  })

  it('is empty without searches', () => {
    expect(buildSearchSeries([], '2026-10-12')).toEqual([])
  })
})

it('formats latency', () => {
  expect(formatLatency(null)).toBe('—')
  expect(formatLatency(812.4)).toBe('812 ms')
  expect(formatLatency(2345)).toBe('2.3 s')
})

const GRAPH: NonNullable<AnalyticsInsights['provision_graph']> = {
  nodes: [
    { id: 'case:a', type: 'case', label: 'Arnesh Kumar v. State of Bihar', case_id: 'a', shared: false },
    { id: 'case:b', type: 'case', label: 'D.K. Basu v. State of West Bengal', case_id: 'b', shared: false },
    { id: 'prov:Section 498A IPC', type: 'section', label: 'Section 498A IPC', count: 1, shared: false },
    { id: 'prov:Section 41 CrPC', type: 'section', label: 'Section 41 CrPC', count: 2, shared: true },
    { id: 'prov:Article 22', type: 'article', label: 'Article 22', count: 2, shared: true },
  ],
  links: [
    { source: 'case:a', target: 'prov:Section 41 CrPC' },
    { source: 'case:b', target: 'prov:Section 41 CrPC' },
    { source: 'case:a', target: 'prov:Article 22' },
    { source: 'case:b', target: 'prov:Article 22' },
    { source: 'case:a', target: 'prov:Section 498A IPC' },
  ],
  shared: [{ name: 'Section 41 CrPC', count: 2 }, { name: 'Article 22', count: 2 }],
}

describe('layoutGraph', () => {
  it('puts judgments left, provisions right, shared provisions first, every link resolved', () => {
    const l = layoutGraph(GRAPH)
    expect(l.cases.every((c) => c.x === 0)).toBe(true)
    expect(l.provisions.every((p) => p.x === 1)).toBe(true)
    expect(l.provisions.slice(0, 2).every((p) => p.shared)).toBe(true)
    expect(l.links).toHaveLength(5)
    expect(l.links.filter((k) => k.shared)).toHaveLength(4)
    const ys = l.provisions.map((p) => p.y)
    expect([...ys].sort((a, b) => a - b)).toEqual(ys)
    expect(l.cases.find((c) => c.id === 'case:a')!.degree).toBe(3)
  })

  it('describes the overlap for screen readers', () => {
    const text = describeGraph(GRAPH, (n) => n.label)
    expect(text).toContain('2 judgments linked through 3 provisions')
    expect(text).toContain('Section 41 CrPC is cited by Arnesh Kumar v. State of Bihar and D.K. Basu v. State of West Bengal')
  })
})
