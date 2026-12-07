import { createContext, useContext } from 'react'
import type { Citation, VerificationRecord, VerificationStatus } from '@/types'

/** What the evidence panel shows: source [rank] of one answer, optionally for one claim. */
export interface EvidenceSelection {
  messageId: string
  rank: number
  claimIndex?: number
}

export interface AnswerCtx {
  messageId: string
  record: VerificationRecord | null
  citations: Citation[]
  showVerification: boolean
  filter: VerificationStatus | null
  hovered: number | null
  setHovered: (i: number | null) => void
  openEvidence: (rank: number, claimIndex?: number) => void
  selected: EvidenceSelection | null
  /** The answer is still streaming: its sources open once the saved message replaces it
   * (a selection made on the temporary streamed copy would point at nothing). */
  pending: boolean
}

export const AnswerContext = createContext<AnswerCtx | null>(null)

export function useAnswer(): AnswerCtx {
  const ctx = useContext(AnswerContext)
  if (!ctx) throw new Error('useAnswer outside an answer')
  return ctx
}

export function citationByRank(citations: Citation[], rank: number): Citation | undefined {
  // Answer markers [n] are the citation's rank (RAGPipeline numbers documents 1..k).
  return citations.find((c) => c.rank === rank)
}
