import {
  BarChart3,
  Bot,
  FlaskConical,
  GitCompareArrows,
  Home,
  Library,
  Search,
  Shield,
  type LucideIcon,
} from 'lucide-react'

/**
 * The app's navigation map, shared by the sidebar, the mobile tab bar and the
 * breadcrumb. Routes are unchanged from the previous shell; only the grouping is.
 */
export type NavEntry = {
  to: string
  icon: LucideIcon
  label: string
  /** Other path prefixes that belong to this item (a judgment's pages belong to the Library). */
  also?: string[]
  /** Shown only to admin users (`user.is_admin`). */
  admin?: boolean
}

export type NavGroup = { label: string; items: NavEntry[]; admin?: boolean }

export const NAV_GROUPS: NavGroup[] = [
  {
    label: 'Research',
    items: [
      { to: '/dashboard', icon: Home, label: 'Dashboard' },
      { to: '/chat', icon: Bot, label: 'Legal AI Chat' },
      { to: '/search', icon: Search, label: 'Search' },
      { to: '/compare', icon: GitCompareArrows, label: 'Compare' },
    ],
  },
  {
    label: 'Library',
    items: [{ to: '/knowledge-base', icon: Library, label: 'Library', also: ['/cases', '/upload'] }],
  },
  {
    label: 'Insights',
    items: [
      { to: '/analytics', icon: BarChart3, label: 'Analytics' },
      // Benchmarks read the whole index (every user's uploads included), so they
      // stay admin-only as before; they are listed here, under Insights, for admins.
      { to: '/benchmarks', icon: FlaskConical, label: 'Benchmarks', admin: true },
    ],
  },
  {
    label: 'Admin',
    admin: true,
    items: [{ to: '/admin', icon: Shield, label: 'Admin Panel', admin: true }],
  },
]

/** Bottom tab bar on phones: the four main destinations. */
export const MOBILE_TABS: NavEntry[] = [
  { to: '/dashboard', icon: Home, label: 'Dashboard' },
  { to: '/chat', icon: Bot, label: 'Chat' },
  { to: '/knowledge-base', icon: Library, label: 'Library', also: ['/cases', '/upload'] },
  { to: '/search', icon: Search, label: 'Search' },
]

export function visibleGroups(isAdmin: boolean): NavGroup[] {
  return NAV_GROUPS.filter((g) => !g.admin || isAdmin)
    .map((g) => ({ ...g, items: g.items.filter((i) => !i.admin || isAdmin) }))
    .filter((g) => g.items.length > 0)
}

export const isActive = (path: string, item: Pick<NavEntry, 'to' | 'also'>) =>
  [item.to, ...(item.also ?? [])].some((p) => path === p || path.startsWith(`${p}/`))

/** The nav entry a path belongs to (for the breadcrumb's first crumb). */
export function entryFor(path: string): NavEntry | undefined {
  for (const g of NAV_GROUPS) for (const i of g.items) if (isActive(path, i)) return i
  return undefined
}
