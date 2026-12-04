import { Link, useLocation, useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import * as DropdownMenu from '@radix-ui/react-dropdown-menu'
import {
  BarChart3,
  Bot,
  ChevronsUpDown,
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

const NAV_GROUPS = [
  {
    label: 'Research',
    items: [
      { to: '/dashboard', icon: Home, label: 'Dashboard' },
      { to: '/knowledge-base', icon: Library, label: 'Browse Library' },
      { to: '/chat', icon: Bot, label: 'Legal AI Chat' },
      { to: '/compare', icon: GitCompareArrows, label: 'Compare Cases' },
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

interface SidebarProps {
  open: boolean
  onClose: () => void
}

export default function Sidebar({ open, onClose }: SidebarProps) {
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
            className="fixed inset-0 z-40 bg-black/60 md:hidden"
          />
        )}
      </AnimatePresence>

      <aside
        className={cn(
          'flex flex-col w-60 flex-shrink-0 bg-card border-r border-border',
          'fixed inset-y-0 left-0 z-50 transition-transform duration-200 ease-out',
          'md:static md:z-auto md:translate-x-0',
          open ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        {/* Logo — the sidebar is too narrow for the full horizontal
            lockup, so just the icon mark is used, paired with a compact
            text wordmark (same treatment as before, new asset). */}
        {/* Same height as the header (h-14) so the two bottom borders form one line. */}
        <div className="h-14 flex-shrink-0 flex items-center px-5 border-b border-border">
          <Link to="/dashboard" className="flex items-center gap-2.5" onClick={onClose}>
            <img
              src="/chronolegal-mark.png"
              alt="ChronoLegal"
              className="w-8 h-8 flex-shrink-0 object-contain"
            />
            <div>
              <p className="font-serif font-bold text-[15px] leading-tight gold-text">ChronoLegal</p>
              <p className="text-[9px] text-muted-foreground uppercase tracking-wider leading-tight">
                Legal Research Platform
              </p>
            </div>
          </Link>
        </div>

        {/* Main nav */}
        <nav aria-label="Main" className="flex-1 px-3 py-4 space-y-5 overflow-y-auto no-scrollbar">
          {NAV_GROUPS.map((group) => (
            <div key={group.label}>
              <p className="px-3 mb-1.5 text-[10px] font-semibold text-muted-foreground/70 uppercase tracking-wider">
                {group.label}
              </p>
              <div className="space-y-0.5">
                {group.items.map((item) => (
                  <NavItem
                    key={item.to}
                    to={item.to}
                    icon={item.icon}
                    label={item.label}
                    active={location.pathname.startsWith(item.to)}
                    onClick={onClose}
                  />
                ))}
              </div>
            </div>
          ))}

          {user?.is_admin && (
            <div>
              <p className="px-3 mb-1.5 text-[10px] font-semibold text-muted-foreground/70 uppercase tracking-wider">
                Admin
              </p>
              <NavItem
                to="/admin"
                icon={Shield}
                label="Admin Panel"
                active={location.pathname.startsWith('/admin')}
                onClick={onClose}
              />
              <NavItem
                to="/benchmarks"
                icon={FlaskConical}
                label="Benchmarks"
                active={location.pathname.startsWith('/benchmarks')}
                onClick={onClose}
              />
            </div>
          )}
        </nav>

        {/* Account menu: Profile, Settings, Sign Out */}
        <div className="p-3 border-t border-border">
          <DropdownMenu.Root>
            <DropdownMenu.Trigger
              aria-label={`Account menu for ${displayName || 'your account'}`}
              className="flex w-full items-center gap-3 rounded-lg px-2 py-2 text-left transition-colors duration-150 hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary data-[state=open]:bg-accent"
            >
              <Avatar name={displayName || undefined} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-foreground">{displayName}</span>
                <span className="block truncate text-xs text-muted-foreground">{user?.email}</span>
              </span>
              <ChevronsUpDown className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
            </DropdownMenu.Trigger>
            <DropdownMenu.Portal>
              <DropdownMenu.Content
                side="top"
                align="start"
                sideOffset={6}
                className="z-[60] w-[var(--radix-dropdown-menu-trigger-width)] min-w-[12rem] rounded-lg border border-border bg-card p-1 shadow-lg"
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
  onClick,
}: {
  to: string
  icon: React.ElementType
  label: string
  active: boolean
  onClick?: () => void
}) {
  return (
    <Link
      to={to}
      onClick={onClick}
      aria-current={active ? 'page' : undefined}
      className={cn(
        'relative flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary',
        active
          ? 'bg-primary/15 text-primary font-medium'
          : 'text-muted-foreground hover:text-foreground hover:bg-accent',
      )}
    >
      {active && (
        <motion.div
          layoutId="sidebar-active"
          className="absolute left-0 w-0.5 h-6 bg-primary rounded-r-full"
          transition={{ duration: 0.18, ease: 'easeOut' }}
        />
      )}
      <Icon className="w-4 h-4 flex-shrink-0" aria-hidden="true" />
      {label}
    </Link>
  )
}
