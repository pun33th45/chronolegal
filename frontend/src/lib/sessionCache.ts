import type { QueryClient } from '@tanstack/react-query'
import { useAuthStore } from '@/store/authStore'

/** Cached server data is per user (permissions such as `can_delete`, chat
 * history, uploads), but query keys are not. When the signed-in user changes —
 * sign-out, or signing in as someone else in the same tab — everything cached
 * is dropped, so the next user never sees the previous user's data or
 * permissions. Returns the unsubscribe function. */
export function clearCacheOnUserChange(qc: QueryClient, store = useAuthStore): () => void {
  return store.subscribe((state, prev) => {
    if ((state.user?.id ?? null) !== (prev.user?.id ?? null)) qc.clear()
  })
}
