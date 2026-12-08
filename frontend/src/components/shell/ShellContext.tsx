import { createContext, useContext } from 'react'
import { useLocation } from 'react-router-dom'

/**
 * Lets the shell run under a path prefix (the dev-only /dev/layouts preview)
 * without its components knowing: `path` is the app path the page stands for
 * (prefix removed) and `href` maps an app path to the URL to link to.
 */
export interface ShellRouting {
  prefix: string
  /** App paths that exist under the prefix; everything else links to the real route. */
  previewed: string[]
}

const Ctx = createContext<ShellRouting>({ prefix: '', previewed: [] })
export const ShellRoutingProvider = Ctx.Provider

export function useShellRouting() {
  const { prefix, previewed } = useContext(Ctx)
  const { pathname } = useLocation()
  const path = prefix && pathname.startsWith(prefix) ? pathname.slice(prefix.length) || '/' : pathname
  const href = (to: string) => {
    if (!prefix) return to
    const base = to.split(/[?#]/)[0]
    return previewed.some((p) => base === p || base.startsWith(`${p}/`)) ? prefix + to : to
  }
  return { path, href }
}
