import { create } from 'zustand'

/** Open state of the ⌘K / Ctrl+K command palette (opened from the header or the shortcut). */
export const usePaletteStore = create<{ open: boolean; setOpen: (open: boolean) => void }>((set) => ({
  open: false,
  setOpen: (open) => set({ open }),
}))
