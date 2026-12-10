import { useSyncExternalStore } from 'react'

/**
 * Which answers currently have "Show verification" on. The toggle's state
 * lives in each AssistantMessage (per answer, hidden by default); this store
 * only mirrors it so the evidence panel — rendered once by the page, outside
 * any answer — can hide verification details (claim labels, statuses, the
 * verifier's highlighted sentence) for the answer whose citation opened it.
 *
 * Keyed by message id and by the verification record object itself, because
 * the page's evidence target carries the answer's record but not its id.
 */
const byMessage = new Set<string>()
const byRecord = new WeakSet<object>()
const listeners = new Set<() => void>()

function emit() {
  listeners.forEach((l) => l())
}

export function setVerificationVisible(messageId: string, record: object | null, visible: boolean): void {
  if (visible) {
    byMessage.add(messageId)
    if (record) byRecord.add(record)
  } else {
    byMessage.delete(messageId)
    if (record) byRecord.delete(record)
  }
  emit()
}

export function isVerificationVisible(target: { messageId?: string; record?: object | null } | null): boolean {
  if (!target) return false
  if (target.messageId !== undefined) return byMessage.has(target.messageId)
  return !!target.record && byRecord.has(target.record)
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

/** True when the answer that owns `target` has its verification shown. */
export function useVerificationVisible(target: { messageId?: string; record?: object | null } | null): boolean {
  return useSyncExternalStore(subscribe, () => isVerificationVisible(target), () => false)
}
