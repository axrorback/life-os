import { useQuery } from '@tanstack/react-query'
import {
  Activity, Bell, CalendarDays, FileText, FolderKanban, Folders, GitBranch, LayoutDashboard, ListTodo, LogOut, Menu, MoonStar, Plug, Repeat, Settings, X,
} from 'lucide-react'
import { Dialog, Popover } from 'radix-ui'
import { type ReactNode, useEffect, useState } from 'react'
import { NavLink, useLocation } from 'react-router'
import { api, call } from '@/api/client'
import { useAction } from '@/lib/actions'
import { formatInstant } from '@/lib/dates'
import { useSession, useUser } from '@/lib/session'
import { cn } from '@/lib/utils'
import { Empty, Loaded } from './layout'
import { Button } from './ui/button'

const GROUPS = [
  { name: null, links: [{ to: '/', label: 'Overview', icon: LayoutDashboard }] },
  {
    name: 'Day',
    links: [
      { to: '/planning', label: 'Planning', icon: CalendarDays },
      { to: '/tasks', label: 'Tasks', icon: ListTodo },
      { to: '/habits', label: 'Habits', icon: Repeat },
      { to: '/prayers', label: 'Prayers', icon: MoonStar },
    ],
  },
  {
    name: 'Work',
    links: [
      { to: '/projects', label: 'Projects', icon: FolderKanban },
      { to: '/github', label: 'GitHub', icon: GitBranch },
      { to: '/activity', label: 'Activity', icon: Activity },
      { to: '/reports', label: 'Reports', icon: FileText },
      { to: '/files', label: 'Files', icon: Folders },
    ],
  },
  {
    name: 'System',
    links: [
      { to: '/integrations', label: 'Integrations', icon: Plug },
      { to: '/settings', label: 'Settings', icon: Settings },
    ],
  },
]

function Navigation() {
  const user = useUser()
  const { signOut } = useSession()
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 items-center gap-2.5 px-5">
        <img src="/icon.svg" alt="" className="size-6" />
        <span className="font-semibold tracking-tight">MyLife OS</span>
      </div>
      <nav aria-label="Main" className="flex-1 overflow-y-auto px-3 py-2">
        {GROUPS.map((group) => (
          <div key={group.name ?? 'top'} className="mb-4">
            {group.name && <p className="px-2.5 pb-1 text-xs text-muted-foreground">{group.name}</p>}
            {group.links.map(({ to, label, icon: Icon }) => (
              <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => cn(
                'flex h-9 items-center gap-2.5 rounded-md px-2.5 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground [&_svg]:size-4',
                isActive && 'bg-muted text-foreground',
              )}>
                <Icon aria-hidden />{label}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
      <div className="flex items-center justify-between gap-2 border-t px-5 py-3">
        <div className="min-w-0 text-sm">
          <p className="truncate font-medium">{user.display_name || user.email}</p>
          {user.display_name && <p className="truncate text-muted-foreground">{user.email}</p>}
        </div>
        <Button variant="ghost" size="icon-sm" aria-label="Sign out" title="Sign out" onClick={signOut}><LogOut /></Button>
      </div>
    </div>
  )
}

function Notifications() {
  const user = useUser()
  const [open, setOpen] = useState(false)
  const unread = useQuery({
    queryKey: ['notifications', 'unread'], refetchInterval: 60_000,
    queryFn: () => call(api.GET('/api/v1/notifications/messages/unread/')),
  })
  const list = useQuery({
    queryKey: ['notifications', 'list'], enabled: open,
    queryFn: () => call(api.GET('/api/v1/notifications/messages/', { params: { query: { page_size: 20 } } })),
  })
  const markRead = useAction(() => call(api.POST('/api/v1/notifications/messages/mark-read/')))
  const count = unread.data?.unread ?? 0
  return (
    <Popover.Root open={open} onOpenChange={(next) => { setOpen(next); if (!next && count) markRead.mutate() }}>
      <Popover.Trigger asChild>
        <Button variant="ghost" size="icon" className="relative" aria-label={count ? `Notifications, ${count} unread` : 'Notifications'}>
          <Bell />
          {count > 0 && <span className="absolute top-1 right-0.5 min-w-4 rounded-full bg-accent px-1 text-[10px] leading-4 font-semibold text-panel">{count > 99 ? '99+' : count}</span>}
        </Button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content align="end" sideOffset={6} className="z-40 max-h-[70dvh] w-[min(24rem,calc(100vw-2rem))] overflow-y-auto rounded-xl border bg-panel p-4 shadow-lg">
          <h2 className="mb-2 font-semibold">Notifications</h2>
          <Loaded query={list}>
            {(data) => data.results.length === 0 ? <Empty title="No notifications yet">Reminders, finished reports and backup results appear here and in Telegram.</Empty> : (
              <ul className="divide-y">
                {data.results.map((item) => (
                  <li key={item.id} className="py-2.5 text-sm">
                    <p className={cn('font-medium', !item.read_at && 'text-accent')}>{item.title}</p>
                    {item.body && <p className="line-clamp-3 whitespace-pre-line text-muted-foreground">{item.body}</p>}
                    <p className="mt-1 text-xs text-muted-foreground">
                      {formatInstant(item.created_at, user.timezone)}
                      {item.status === 'failed' && ` · not delivered to Telegram: ${item.error}`}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </Loaded>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  )
}

export function Shell({ children }: { children: ReactNode }) {
  const [menuOpen, setMenuOpen] = useState(false)
  const { pathname } = useLocation()
  useEffect(() => {
    setMenuOpen(false)
    window.scrollTo(0, 0)
  }, [pathname])
  return (
    <div className="min-h-dvh lg:pl-60">
      <a href="#content" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-panel focus:p-2">Skip to content</a>
      <aside className="fixed inset-y-0 left-0 hidden w-60 border-r bg-panel lg:block"><Navigation /></aside>
      <div className="sticky top-0 z-30 flex h-14 items-center justify-between border-b bg-panel px-3 lg:absolute lg:top-0 lg:right-0 lg:border-0 lg:bg-transparent">
        <Dialog.Root open={menuOpen} onOpenChange={setMenuOpen}>
          <Dialog.Trigger asChild>
            <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open menu"><Menu /></Button>
          </Dialog.Trigger>
          <Dialog.Portal>
            <Dialog.Overlay className="fixed inset-0 z-40 bg-black/45" />
            <Dialog.Content aria-describedby={undefined} className="fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] border-r bg-panel data-[state=open]:animate-in data-[state=open]:slide-in-from-left">
              <Dialog.Title className="sr-only">Menu</Dialog.Title>
              <Dialog.Close asChild><Button variant="ghost" size="icon" className="absolute top-2.5 right-2" aria-label="Close menu"><X /></Button></Dialog.Close>
              <Navigation />
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
        <span className="font-semibold tracking-tight lg:hidden">MyLife OS</span>
        <Notifications />
      </div>
      <main id="content" className="lg:pt-6">{children}</main>
    </div>
  )
}
