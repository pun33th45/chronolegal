import { Link } from 'react-router-dom'
import { cn } from '@/utils/cn'
import { isActive, MOBILE_TABS } from './nav'
import { useShellRouting } from './ShellContext'

/** Phones: the four main destinations, always one tap away. */
export function MobileTabBar() {
  const { path, href } = useShellRouting()
  return (
    <nav
      aria-label="Main sections"
      className="fixed inset-x-0 bottom-0 z-overlay border-t border-border bg-card/90 pb-[env(safe-area-inset-bottom)] backdrop-blur-md"
    >
      <ul className="grid grid-cols-4">
        {MOBILE_TABS.map((t) => {
          const active = isActive(path, t)
          return (
            <li key={t.to}>
              <Link
                to={href(t.to)}
                aria-current={active ? 'page' : undefined}
                className={cn(
                  'relative flex h-14 flex-col items-center justify-center gap-1 text-[11px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring',
                  active ? 'text-foreground' : 'text-muted-foreground hover:text-foreground',
                )}
              >
                {active && <span aria-hidden="true" className="absolute top-0 h-[3px] w-8 rounded-b-full bg-primary" />}
                <t.icon className={cn('h-5 w-5', active && 'text-interactive-ink')} aria-hidden="true" />
                {t.label}
              </Link>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
