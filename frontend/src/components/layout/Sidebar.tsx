import { useEffect, useRef } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import * as DropdownMenu from '@radix-ui/react-dropdown-menu'
import {
  BarChart3,
  Bot,
  ChevronsUpDown,
  PanelLeftClose,
  PanelLeftOpen,
  FileUp,
  FlaskConical,
  GitCompareArrows,
  Home,
  Library,
  LogOut,
  Search,
  Settings,
  Shield,
  User,
} from 'lucide-react'
import { cn } from '@/utils/cn'
import { useAuthStore } from '@/store/authStore'
import { authApi } from '@/services/api'
import { Avatar } from '@/components/ui/Avatar'
import { titleCase } from '@/lib/caseMeta'

type NavEntry = { to: string; icon: React.ElementType; label: string; also?: string[] }

const NAV_GROUPS: { label: string; items: NavEntry[] }[] = [
  {
    label: 'Research',
    items: [
      { to: '/dashboard', icon: Home, label: 'Dashboard' },
      // A judgment's own pages belong to the Library.
      { to: '/knowledge-base', icon: Library, label: 'Library', also: ['/cases'] },
      { to: '/chat', icon: Bot, label: 'Legal AI Chat' },
      { to: '/compare', icon: GitCompareArrows, label: 'Compare' },
      { to: '/search', icon: Search, label: 'Search' },
    ],
  },
  {
    label: 'Documents',
    items: [{ to: '/upload', icon: FileUp, label: 'Upload Judgment' }],
  },
  {
    label: 'Insights',
    // Benchmarks are admin-only (they read the whole index, every user's
    // uploads included): listed under Admin below.
    items: [{ to: '/analytics', icon: BarChart3, label: 'Analytics' }],
  },
]

const MENU_ITEM =
  'flex cursor-pointer select-none items-center gap-2.5 rounded-md px-2.5 py-2 text-sm text-foreground outline-none transition-colors duration-150 data-[highlighted]:bg-accent'

/** Key that collapses / expands the sidebar on wide screens (AppLayout). */
export const SIDEBAR_SHORTCUT = '['

const isActive = (path: string, item: NavEntry) =>
  [item.to, ...(item.also ?? [])].some((p) => path === p || path.startsWith(`${p}/`))

interface SidebarProps {
  /** Mobile drawer open. */
  open: boolean
  onClose: () => void
  /** Narrow screens: the sidebar is a drawer (dialog) rather than a column. */
  mobile: boolean
  /** Wide screens: icon-only rail. */
  collapsed: boolean
  onToggleCollapsed: () => void
}

export default function Sidebar({ open, onClose, mobile, collapsed: collapsedPref, onToggleCollapsed }: SidebarProps) {
  const collapsed = collapsedPref && !mobile
  const asideRef = useRef<HTMLElement>(null)
  const location = useLocation()
  const navigate = useNavigate()
  const { user, logout, refreshToken } = useAuthStore()

  function handleLogout() {
    // Revoke the refresh token server-side (best effort: sign-out on this
    // device must not wait for, or depend on, the network).
    if (refreshToken) authApi.logout(refreshToken).catch(() => {})
    logout()
    navigate('/login')
  }

  const displayName = titleCase(user?.full_name || user?.username || '')
  const drawerOpen = mobile && open

  // Mobile drawer: focus moves into it on open and back to the menu button
  // on close; Escape closes; Tab stays inside while it is open.
  const wasOpen = useRef(false)
  useEffect(() => {
    if (drawerOpen) {
      asideRef.current?.querySelector<HTMLElement>('nav a')?.focus()
    } else if (wasOpen.current) {
      document.getElementById('nav-menu-button')?.focus()
    }
    wasOpen.current = drawerOpen
  }, [drawerOpen])

  function onKeyDown(e: React.KeyboardEvent) {
    if (!drawerOpen) return
    if (e.key === 'Escape') {
      e.stopPropagation()
      onClose()
      return
    }
    if (e.key !== 'Tab') return
    const items = [...(asideRef.current?.querySelectorAll<HTMLElement>('a[href], button:not([disabled])') ?? [])]
    if (!items.length) return
    const first = items[0]
    const last = items[items.length - 1]
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault()
      last.focus()
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault()
      first.focus()
    }
  }

  return (
    <>
      {/* Mobile backdrop */}
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            aria-hidden="true"
            className="fixed inset-0 z-40 bg-black/60 md:hidden"
          />
        )}
      </AnimatePresence>

      <aside
        id="app-sidebar"
        ref={asideRef}
        onKeyDown={onKeyDown}
        {...(mobile
          ? { role: 'dialog', 'aria-modal': drawerOpen || undefined, 'aria-label': 'Navigation' }
          : { 'aria-label': 'Sidebar' })}
        // Off-screen drawer: not reachable by Tab or screen readers.
        inert={mobile && !open ? true : undefined}
        data-collapsed={collapsed || undefined}
        className={cn(
          'flex flex-col flex-shrink-0 bg-structure text-structure-foreground border-r border-structure-border',
          'fixed inset-y-0 left-0 z-50 transition-[transform,width] duration-200 ease-out motion-reduce:transition-none',
          'md:static md:z-auto md:translate-x-0',
          collapsed ? 'w-16' : 'w-60',
          open ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        {/* Logo — the sidebar is too narrow for the full horizontal
            lockup, so just the icon mark is used, paired with a compact
            text wordmark (same treatment as before, new asset). */}
        {/* Same height as the header (h-14) so the two bottom borders form one line. */}
        <div className={cn('h-14 flex-shrink-0 flex items-center border-b border-structure-border', collapsed ? 'justify-center px-2' : 'px-5')}>
          <Link
            to="/dashboard"
            className="flex items-center gap-2.5 rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-structure-ring"
            onClick={onClose}
            aria-label={collapsed ? 'ChronoLegal — Dashboard' : undefined}
          >
            <img
              src="/chronolegal-mark-light.png"
              alt={collapsed ? '' : 'ChronoLegal'}
              className="w-8 h-8 flex-shrink-0 object-contain"
            />
            <div className={cn(collapsed && 'sr-only')}>
              <p className="font-serif font-bold text-[15px] leading-tight text-structure-foreground">Chrono<span className="text-structure-indicator">Legal</span></p>
              <p className="text-[9px] text-structure-muted uppercase tracking-wider leading-tight">
                Legal Research Platform
              </p>
            </div>
          </Link>
        </div>

        {/* Main nav */}
        <nav aria-label="Main" className={cn('flex-1 py-4 space-y-5 overflow-y-auto no-scrollbar', collapsed ? 'px-2' : 'px-3')}>
          {NAV_GROUPS.map((group) => (
            <div key={group.label} role="group" aria-labelledby={`nav-group-${group.label}`}>
              <p
                id={`nav-group-${group.label}`}
                className={cn(
                  'px-3 mb-1.5 text-[10px] font-semibold text-structure-muted uppercase tracking-[0.14em]',
                  collapsed && 'sr-only',
                )}
              >
                {group.label}
              </p>
              <div className="space-y-0.5">
                {group.items.map((item) => (
                  <NavItem
                    key={item.to}
                    to={item.to}
                    icon={item.icon}
                    label={item.label}
                    active={isActive(location.pathname, item)}
                    collapsed={collapsed}
                    onClick={onClose}
                  />
                ))}
              </div>
            </div>
          ))}

          {user?.is_admin && (
            <div>
              <p className={cn('px-3 mb-1.5 text-[10px] font-semibold text-structure-muted uppercase tracking-[0.14em]', collapsed && 'sr-only')}>
                Admin
              </p>
              <NavItem
                to="/admin"
                icon={Shield}
                label="Admin Panel"
                active={location.pathname.startsWith('/admin')}
                collapsed={collapsed}
                onClick={onClose}
              />
              <NavItem
                to="/benchmarks"
                icon={FlaskConical}
                label="Benchmarks"
                active={location.pathname.startsWith('/benchmarks')}
                collapsed={collapsed}
                onClick={onClose}
              />
            </div>
          )}
        </nav>

        {/* Wide screens: collapse to an icon rail ([ key). */}
        {!mobile && (
          <div className={cn('px-3 pb-2', collapsed && 'px-2')}>
            <button
              type="button"
              onClick={onToggleCollapsed}
              aria-expanded={!collapsed}
              aria-controls="app-sidebar"
              aria-keyshortcuts={SIDEBAR_SHORTCUT}
              title={`${collapsed ? 'Expand' : 'Collapse'} sidebar (${SIDEBAR_SHORTCUT})`}
              className={cn(
                'flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm text-structure-muted transition-colors hover:bg-structure-accent hover:text-structure-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-structure-ring',
                collapsed && 'justify-center px-0',
              )}
            >
              {collapsed ? <PanelLeftOpen className="h-4 w-4" aria-hidden="true" /> : <PanelLeftClose className="h-4 w-4" aria-hidden="true" />}
              <span className={cn('flex-1 text-left', collapsed && 'sr-only')}>{collapsed ? 'Expand sidebar' : 'Collapse sidebar'}</span>
              {!collapsed && (
                <kbd className="rounded border border-structure-border bg-structure-raised px-1.5 py-0.5 font-sans text-[11px]" aria-hidden="true">
                  {SIDEBAR_SHORTCUT}
                </kbd>
              )}
            </button>
          </div>
        )}

        {/* Account menu: Profile, Settings, Sign Out */}
        <div className={cn('border-t border-structure-border', collapsed ? 'p-2' : 'p-3')}>
          <DropdownMenu.Root>
            <DropdownMenu.Trigger
              className={cn(
                'flex w-full items-center gap-3 rounded-lg px-2 py-2 text-left transition-colors duration-150 hover:bg-structure-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-structure-ring data-[state=open]:bg-structure-accent',
                collapsed && 'justify-center px-0',
              )}
            >
              <span aria-hidden="true"><Avatar name={displayName || undefined} className="bg-structure-indicator/20 text-structure-foreground ring-1 ring-structure-indicator/40" /></span>
              {/* Named by its visible text (WCAG 2.5.3), prefixed for screen readers. */}
              <span className="sr-only">Account menu: </span>
              <span className={cn('min-w-0 flex-1', collapsed && 'sr-only')}>
                <span className="block truncate text-sm font-medium text-structure-foreground">{displayName}</span>
                <span className="block truncate text-xs text-structure-muted">{user?.email}</span>
              </span>
              {!collapsed && <ChevronsUpDown className="h-4 w-4 shrink-0 text-structure-muted" aria-hidden="true" />}
            </DropdownMenu.Trigger>
            <DropdownMenu.Portal>
              <DropdownMenu.Content
                side="top"
                align="start"
                sideOffset={6}
                className="z-[60] w-[var(--radix-dropdown-menu-trigger-width)] min-w-[13rem] rounded-lg border border-border bg-card p-1 shadow-lg"
              >
                <DropdownMenu.Item asChild className={MENU_ITEM}>
                  <Link to="/profile" onClick={onClose}>
                    <User className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                    Profile
                  </Link>
                </DropdownMenu.Item>
                <DropdownMenu.Item asChild className={MENU_ITEM}>
                  <Link to="/settings" onClick={onClose}>
                    <Settings className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                    Settings
                  </Link>
                </DropdownMenu.Item>
                <DropdownMenu.Separator className="my-1 h-px bg-border" />
                <DropdownMenu.Item onSelect={handleLogout} className={cn(MENU_ITEM, 'text-destructive data-[highlighted]:bg-destructive/10')}>
                  <LogOut className="h-4 w-4" aria-hidden="true" />
                  Sign Out
                </DropdownMenu.Item>
              </DropdownMenu.Content>
            </DropdownMenu.Portal>
          </DropdownMenu.Root>
        </div>
      </aside>
    </>
  )
}

function NavItem({
  to,
  icon: Icon,
  label,
  active,
  collapsed,
  onClick,
}: {
  to: string
  icon: React.ElementType
  label: string
  active: boolean
  collapsed?: boolean
  onClick?: () => void
}) {
  return (
    <Link
      to={to}
      onClick={onClick}
      aria-current={active ? 'page' : undefined}
      title={collapsed ? label : undefined}
      className={cn(
        'relative flex items-center gap-3 rounded-lg py-2.5 text-sm transition-colors duration-150',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-structure-ring focus-visible:ring-offset-1 focus-visible:ring-offset-structure',
        collapsed ? 'justify-center px-0' : 'px-3',
        // Active: brass bar + faint tint, light text (no gold text or outline).
        active
          ? 'bg-structure-accent text-structure-foreground font-semibold'
          : 'text-structure-muted hover:text-structure-foreground hover:bg-structure-accent/60',
      )}
    >
      {active && (
        <motion.div
          layoutId="sidebar-active"
          aria-hidden="true"
          className="absolute left-0 w-1 h-6 bg-structure-indicator rounded-r-full"
          transition={{ duration: 0.18, ease: 'easeOut' }}
        />
      )}
      <Icon className="w-4 h-4 flex-shrink-0" aria-hidden="true" />
      <span className={cn(collapsed && 'sr-only')}>{label}</span>
    </Link>
  )
}
