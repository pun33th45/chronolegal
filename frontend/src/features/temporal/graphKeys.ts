import type { TemporalRelation } from '@/types'

/** Stable key for a relation edge (a pair of events carries at most one relation of a type). */
export const relationKey = (r: TemporalRelation) => `${r.source}>${r.relation}>${r.target}`
