import { CheckCircle2, Contrast, HelpCircle, XCircle, type LucideIcon } from 'lucide-react'
import type { VerificationStatus } from '@/types'

export type VerificationKey = VerificationStatus | 'UNKNOWN'

/** One place for status label, icon and token colours. Colour is never the
 * only signal: every use shows the icon and/or the label too. */
export const VERIFY: Record<VerificationKey, {
  label: string
  short: string
  icon: LucideIcon
  text: string
  bg: string
  ring: string
  decoration: string
  bar: string
}> = {
  SUPPORTED: {
    label: 'Supported', short: 'supported', icon: CheckCircle2,
    text: 'text-verify-supported', bg: 'bg-verify-supported/10', ring: 'ring-verify-supported/30',
    decoration: 'decoration-verify-supported/45', bar: 'bg-verify-supported',
  },
  PARTIALLY_SUPPORTED: {
    label: 'Partially supported', short: 'partially supported', icon: Contrast,
    text: 'text-verify-partial', bg: 'bg-verify-partial/10', ring: 'ring-verify-partial/35',
    decoration: 'decoration-verify-partial/80', bar: 'bg-verify-partial',
  },
  UNSUPPORTED: {
    label: 'Unsupported', short: 'unsupported', icon: XCircle,
    text: 'text-verify-unsupported', bg: 'bg-verify-unsupported/10', ring: 'ring-verify-unsupported/30',
    decoration: 'decoration-verify-unsupported/70', bar: 'bg-verify-unsupported',
  },
  UNKNOWN: {
    label: 'Not verifiable', short: 'not verifiable', icon: HelpCircle,
    text: 'text-verify-unknown', bg: 'bg-verify-unknown/10', ring: 'ring-verify-unknown/30',
    decoration: 'decoration-verify-unknown/50', bar: 'bg-verify-unknown',
  },
}
