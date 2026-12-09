import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import { useQuery } from '@tanstack/react-query'
import * as DropdownMenu from '@radix-ui/react-dropdown-menu'
import {
  ChevronDown,
  ChevronsUpDown,
  LogOut,
  Monitor,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Settings,
  Sun,
  User,
} from 'lucide-react'
import { cn } from '@/utils/cn'
import { useAuthStore } from '@/store/authStore'
import { authApi, casesApi, chatApi } from '@/services/api'
import { Avatar } from '@/components/ui/Avatar'
import { Tooltip } from '@/components/ui/Tooltip'
import { titleCase } from '@/lib/caseMeta'
import { useTheme, type ThemeChoice } from '@/lib/theme'
import { isActive, visibleGroups, type NavEntry } from './nav'
import { useShellRouting } from './ShellContext'

/** Key that collapses / expands the sidebar (opens the drawer on phones). */
export const SIDEBAR_SHORTCUT = '['

const MENU_ITEM =
  'flex cursor-pointer select-none items-center gap-2.5 rounded-md px-2.5 py-2 text-sm text-foreground outline-none transition-colors duration-150 data-[highlighted]:bg-accent'

const FOCUS = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-structure-ring focus-visible:ring-offset-1 focus-visible:ring-offset-structure'

interface Props {
  /** Phones: the sidebar is a slide-over drawer. */
  mobile: boolean
  open: boolean
  onClose: () => void
  /** Wide screens: 64 px icon rail. */
  collapsed: boolean
  onToggleCollapsed: () => void
}

export function ShellSidebar({ mobile, open, onClose, collapsed: collapsedPref, onToggleCollapsed }: Props) {
  const collapsed = collapsedPref && !mobile
  const asideRef = useRef<HTMLElement>(null)
  const navigate = useNavigate()
  const { path, href } = useShellRouting()
  const { user, logout, refreshToken } = useAuthStore()
  const isAdmin = !!user?.is_admin
  const displayName = titleCase(user?.full_name || user?.username || '')
  const drawerOpen = mobile && open

  // Same queries (and cache keys) as the dashboard: no extra requests.
  const stats = useQuery({ queryKey: ['cases', 'stats'], queryFn: casesApi.stats, staleTime: 60_000 })
  const conversations = useQuery({ queryKey: ['conversations'], queryFn: () => chatApi.getConversations(), staleTime: 30_000 })
  const recentChats = (conversations.data ?? []).slice(0, 3)

  function handleLogout() {
    if (refreshToken) authApi.logout(refreshToken).catch(() => {})
    logout()
    navigate('/login')
  }

  // Drawer: focus moves in on open and back to the menu button on close;
  // Escape closes; Tab stays inside while open.
  const wasOpen = useRef(false)
  useEffect(() => {
    if (drawerOpen) asideRef.current?.querySelector<HTMLElement>('a[href], button')?.focus()
    else if (wasOpen.current) document.getElementById('nav-menu-button')?.focus()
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
    const [first, last] = [items[0], items[items.length - 1]]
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
      <AnimatePresence>
        {drawerOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            aria-hidden="true"
            className="fixed inset-0 z-40 bg-structure/60 backdrop-blur-[2px]"
          />
        )}
      </AnimatePresence>

      <aside
        id="app-sidebar"
        ref={asideRef}
        onKeyDown={onKeyDown}
        {...(mobile ? { role: 'dialog', 'aria-modal': drawerOpen || undefined, 'aria-label': 'Navigation' } : { 'aria-label': 'Sidebar' })}
        inert={mobile && !open ? true : undefined}
        data-collapsed={collapsed || undefined}
        className={cn(
          'flex flex-col flex-shrink-0 bg-structure text-structure-foreground border-r border-structure-border',
          'transition-[transform,width] duration-200 ease-out motion-reduce:transition-none',
          mobile ? 'fixed inset-y-0 left-0 z-50 w-72 shadow-2xl' : 'relative',
          mobile && (open ? 'translate-x-0' : '-translate-x-full'),
          !mobile && (collapsed ? 'w-16' : 'w-64'),
        )}
      >
        {/* Brand + collapse */}
        <div className={cn('flex h-14 flex-shrink-0 items-center gap-2', collapsed ? 'justify-center px-2' : 'px-4')}>
          <Link
            to={href('/dashboard')}
            onClick={onClose}
            aria-label={collapsed ? 'ChronoLegal — Dashboard' : undefined}
            className={cn('flex min-w-0 items-center gap-2.5 rounded-md', FOCUS)}
          >
            <img src="/chronolegal-mark-light.png" alt={collapsed ? '' : 'ChronoLegal'} className="h-8 w-8 flex-shrink-0 object-contain" />
            <span className={cn('font-serif text-[16px] font-bold leading-none', collapsed && 'sr-only')}>
              Chrono<span className="text-structure-indicator">Legal</span>
            </span>
          </Link>
          {!mobile && !collapsed && (
            <CollapseButton collapsed={false} onClick={onToggleCollapsed} className="ml-auto" />
          )}
        </div>

        {/* The shell's one primary action */}
        <div className={cn('pb-2 pt-1', collapsed ? 'px-2' : 'px-3')}>
          <RailTip show={collapsed} label="New research">
            <Link
              to={href('/chat')}
              onClick={onClose}
              aria-label={collapsed ? 'New research' : undefined}
              className={cn(
                'flex h-10 items-center justify-center gap-2 rounded-lg bg-primary text-sm font-semibold text-primary-foreground shadow-sm',
                'transition-[background-color,transform] duration-150 hover:bg-primary/90 active:scale-[0.98] motion-reduce:transition-none',
                FOCUS,
              )}
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              <span className={cn(collapsed && 'sr-only')}>New research</span>
            </Link>
          </RailTip>
        </div>

        <nav aria-label="Main" className={cn('no-scrollbar flex-1 space-y-5 overflow-y-auto py-3', collapsed ? 'px-2' : 'px-3')}>
          {visibleGroups(isAdmin).map((group) => (
            <div key={group.label} role="group" aria-labelledby={`nav-group-${group.label}`}>
              <p
                id={`nav-group-${group.label}`}
                className={cn('mb-1.5 px-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-structure-muted', collapsed && 'sr-only')}
              >
                {group.label}
              </p>
              <ul className="space-y-0.5">
                {group.items.map((item) => (
                  <li key={item.to}>
                    <NavItem
                      item={item}
                      href={href(item.to)}
                      active={isActive(path, item)}
                      collapsed={collapsed}
                      onClick={onClose}
                      badge={item.to === '/knowledge-base' ? stats.data?.total_judgments : undefined}
                      action={
                        item.to === '/knowledge-base' && !collapsed ? (
                          <Tooltip content="Upload a judgment" side="right">
                            <Link
                              to={href('/upload')}
                              onClick={onClose}
                              aria-label="Upload a judgment"
                              className={cn(
                                'flex h-6 w-6 items-center justify-center rounded-md text-structure-muted transition-colors hover:bg-structure-raised hover:text-structure-foreground',
                                FOCUS,
                              )}
                            >
                              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                            </Link>
                          </Tooltip>
                        ) : undefined
                      }
                    />
                    {item.to === '/chat' && !collapsed && recentChats.length > 0 && (
                      <RecentChats chats={recentChats} path={path} href={href} onNavigate={onClose} />
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>

        {!mobile && collapsed && (
          <div className="flex justify-center pb-2">
            <CollapseButton collapsed onClick={onToggleCollapsed} />
          </div>
        )}

        {/* Account: profile, settings, theme, sign out */}
        <div className={cn('border-t border-structure-border', collapsed ? 'p-2' : 'p-3')}>
          <AccountMenu
            collapsed={collapsed}
            name={displayName}
            email={user?.email ?? ''}
            onNavigate={onClose}
            onLogout={handleLogout}
          />
        </div>
      </aside>
    </>
  )
}

function RailTip({ show, label, children }: { show: boolean; label: string; children: React.ReactElement }) {
  return show ? (
    <Tooltip content={label} side="right">
      {children}
    </Tooltip>
  ) : (
    children
  )
}

function CollapseButton({ collapsed, onClick, className }: { collapsed: boolean; onClick: () => void; className?: string }) {
  const label = `${collapsed ? 'Expand' : 'Collapse'} sidebar`
  return (
    <Tooltip content={`${label} (${SIDEBAR_SHORTCUT})`} side="right">
      <button
        type="button"
        onClick={onClick}
        aria-label={label}
        aria-expanded={!collapsed}
        aria-controls="app-sidebar"
        aria-keyshortcuts={SIDEBAR_SHORTCUT}
        className={cn(
          'flex h-8 w-8 items-center justify-center rounded-md text-structure-muted transition-colors hover:bg-structure-accent hover:text-structure-foreground',
          FOCUS,
          className,
        )}
      >
        {collapsed ? <PanelLeftOpen className="h-4 w-4" aria-hidden="true" /> : <PanelLeftClose className="h-4 w-4" aria-hidden="true" />}
      </button>
    </Tooltip>
  )
}

function NavItem({
  item,
  href,
  active,
  collapsed,
  onClick,
  badge,
  action,
}: {
  item: NavEntry
  href: string
  active: boolean
  collapsed: boolean
  onClick: () => void
  badge?: number
  action?: React.ReactNode
}) {
  const Icon = item.icon
  const link = (
    <Link
      to={href}
      onClick={onClick}
      aria-current={active ? 'page' : undefined}
      className={cn(
        'group/nav relative flex min-w-0 flex-1 items-center gap-3 rounded-lg py-2 text-sm transition-colors duration-150',
        FOCUS,
        collapsed ? 'h-10 justify-center px-0' : 'px-3',
        // Active: gold bar and gold icon, a lighter surface, bright text. Hover: soft highlight. No outlines.
        active
          ? 'bg-structure-accent font-medium text-structure-foreground'
          : 'text-structure-muted hover:bg-structure-accent/60 hover:text-structure-foreground',
      )}
    >
      {active && (
        <motion.span
          layoutId="shell-nav-active"
          aria-hidden="true"
          className="absolute left-0 top-1/2 h-5 w-[3px] -translate-y-1/2 rounded-r-full bg-structure-indicator"
          transition={{ duration: 0.18, ease: 'easeOut' }}
        />
      )}
      <Icon
        className={cn(
          'h-[18px] w-[18px] flex-shrink-0 transition-colors duration-150',
          active ? 'text-structure-indicator' : 'opacity-80 group-hover/nav:opacity-100',
        )}
        aria-hidden="true"
      />
      <span className={cn('flex-1 truncate', collapsed && 'sr-only')}>{item.label}</span>
      {badge !== undefined && !collapsed && (
        <span className="rounded-full bg-structure-raised px-1.5 py-px text-[11px] font-medium tabular-nums text-structure-muted">
          <span className="sr-only">, </span>
          {badge}
          <span className="sr-only"> judgments</span>
        </span>
      )}
    </Link>
  )
  return (
    <div className="flex items-center gap-1">
      {collapsed ? (
        <Tooltip content={item.label} side="right">
          {link}
        </Tooltip>
      ) : (
        link
      )}
      {action}
    </div>
  )
}

function RecentChats({
  chats,
  path,
  href,
  onNavigate,
}: {
  chats: { id: string; title: string }[]
  path: string
  href: (to: string) => string
  onNavigate: () => void
}) {
  const [open, setOpen] = useState(true)
  return (
    <div className="mb-1 ml-[22px] mt-0.5 border-l border-structure-border pl-2">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-controls="recent-chats"
        className={cn('flex w-full items-center gap-1 rounded px-1.5 py-1 text-[11px] text-structure-muted hover:text-structure-foreground', FOCUS)}
      >
        <ChevronDown className={cn('h-3 w-3 transition-transform motion-reduce:transition-none', !open && '-rotate-90')} aria-hidden="true" />
        Recent
      </button>
      {open && (
        <ul id="recent-chats" className="space-y-px">
          {chats.map((c) => {
            const active = path === `/chat/${c.id}`
            return (
              <li key={c.id}>
                <Link
                  to={href(`/chat/${c.id}`)}
                  onClick={onNavigate}
                  aria-current={active ? 'page' : undefined}
                  title={c.title}
                  className={cn(
                    'block truncate rounded-md px-1.5 py-1 text-[12.5px] transition-colors',
                    FOCUS,
                    active ? 'bg-structure-accent text-structure-foreground' : 'text-structure-muted hover:bg-structure-accent/60 hover:text-structure-foreground',
                  )}
                >
                  {c.title || 'Untitled research'}
                </Link>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

const THEMES: { value: ThemeChoice; label: string; icon: React.ElementType }[] = [
  { value: 'light', label: 'Light', icon: Sun },
  { value: 'dark', label: 'Dark', icon: Moon },
  { value: 'system', label: 'System', icon: Monitor },
]

function AccountMenu({
  collapsed,
  name,
  email,
  onNavigate,
  onLogout,
}: {
  collapsed: boolean
  name: string
  email: string
  onNavigate: () => void
  onLogout: () => void
}) {
  const { choice, setTheme } = useTheme()
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger
        className={cn(
          'flex w-full items-center gap-3 rounded-lg px-2 py-2 text-left transition-colors duration-150 hover:bg-structure-accent data-[state=open]:bg-structure-accent',
          FOCUS,
          collapsed && 'justify-center px-0',
        )}
      >
        <span aria-hidden="true">
          <Avatar name={name || undefined} className="bg-structure-raised text-structure-foreground ring-1 ring-structure-border" />
        </span>
        <span className="sr-only">Account menu: </span>
        <span className={cn('min-w-0 flex-1', collapsed && 'sr-only')}>
          <span className="block truncate text-sm font-medium text-structure-foreground">{name}</span>
          <span className="block truncate text-xs text-structure-muted">{email}</span>
        </span>
        {!collapsed && <ChevronsUpDown className="h-4 w-4 shrink-0 text-structure-muted" aria-hidden="true" />}
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          side={collapsed ? 'right' : 'top'}
          align={collapsed ? 'end' : 'start'}
          sideOffset={8}
          className="z-[60] w-[15rem] rounded-xl border border-border bg-popover p-1 text-popover-foreground shadow-lg animate-fade-in"
        >
          <DropdownMenu.Item asChild className={MENU_ITEM}>
            <Link to="/profile" onClick={onNavigate}>
              <User className="h-4 w-4 text-muted-foreground" aria-hidden="true" /> Profile
            </Link>
          </DropdownMenu.Item>
          <DropdownMenu.Item asChild className={MENU_ITEM}>
            <Link to="/settings" onClick={onNavigate}>
              <Settings className="h-4 w-4 text-muted-foreground" aria-hidden="true" /> Settings
            </Link>
          </DropdownMenu.Item>
          <DropdownMenu.Separator className="my-1 h-px bg-border" />
          <DropdownMenu.Label className="px-2.5 pb-1 pt-1.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
            Theme
          </DropdownMenu.Label>
          <DropdownMenu.RadioGroup value={choice} onValueChange={(v) => setTheme(v as ThemeChoice)}>
            {THEMES.map((t) => (
              <DropdownMenu.RadioItem key={t.value} value={t.value} className={cn(MENU_ITEM, 'data-[state=checked]:font-medium')}>
                <t.icon className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                <span className="flex-1">{t.label}</span>
                <DropdownMenu.ItemIndicator>
                  <span className="h-1.5 w-1.5 rounded-full bg-interactive" aria-hidden="true" />
                </DropdownMenu.ItemIndicator>
              </DropdownMenu.RadioItem>
            ))}
          </DropdownMenu.RadioGroup>
          <DropdownMenu.Separator className="my-1 h-px bg-border" />
          <DropdownMenu.Item onSelect={onLogout} className={cn(MENU_ITEM, 'text-destructive data-[highlighted]:bg-destructive/10')}>
            <LogOut className="h-4 w-4" aria-hidden="true" /> Sign out
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  )
}
