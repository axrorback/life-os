import { useEffect, useSyncExternalStore } from 'react'

export type Theme = 'system' | 'light' | 'dark'

const system = matchMedia('(prefers-color-scheme: dark)')
const listeners = new Set<() => void>()

const read = (): Theme => {
  try {
    const value = localStorage.getItem('theme')
    return value === 'light' || value === 'dark' ? value : 'system'
  } catch {
    return 'system' // storage is blocked
  }
}
let theme = read()

export function setTheme(next: Theme) {
  theme = next
  try {
    if (next === 'system') localStorage.removeItem('theme')
    else localStorage.setItem('theme', next)
  } catch {
    // the choice then lasts until the page is closed
  }
  listeners.forEach((notify) => notify())
}

const subscribe = (notify: () => void) => {
  listeners.add(notify)
  system.addEventListener('change', notify)
  return () => {
    listeners.delete(notify)
    system.removeEventListener('change', notify)
  }
}

export function useTheme() {
  const chosen = useSyncExternalStore(subscribe, () => theme)
  const prefersDark = useSyncExternalStore(subscribe, () => system.matches)
  const resolved = chosen === 'system' ? (prefersDark ? 'dark' : 'light') : chosen
  useEffect(() => {
    document.documentElement.classList.toggle('dark', resolved === 'dark')
  }, [resolved])
  return { theme: chosen, resolved } as const
}
