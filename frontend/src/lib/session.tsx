import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, createContext, use, useEffect, useMemo, useState } from 'react'
import { type Schema, api, call, restoreSession, setSignedOutHandler, signIn, signOut } from '@/api/client'
import { localDay } from './dates'

type Status = 'loading' | 'signed-out' | 'signed-in'

const SessionContext = createContext<{
  status: Status
  signIn: (email: string, password: string) => Promise<void>
  signOut: () => Promise<void>
} | null>(null)

export function SessionProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>('loading')
  const queries = useQueryClient()

  useEffect(() => {
    setSignedOutHandler(() => {
      queries.clear()
      setStatus('signed-out')
    })
    restoreSession().then((ok) => setStatus(ok ? 'signed-in' : 'signed-out'))
  }, [queries])

  const value = useMemo(
    () => ({
      status,
      signIn: async (email: string, password: string) => {
        await signIn(email, password)
        setStatus('signed-in')
      },
      signOut: async () => {
        await signOut()
        queries.clear()
        setStatus('signed-out')
      },
    }),
    [status, queries],
  )
  return <SessionContext value={value}>{children}</SessionContext>
}

export function useSession() {
  const session = use(SessionContext)
  if (!session) throw new Error('useSession needs a SessionProvider')
  return session
}

const UserContext = createContext<Schema<'User'> | null>(null)

export const useMe = () => useQuery({ queryKey: ['me'], queryFn: () => call(api.GET('/api/v1/accounts/me/')) })

export const UserProvider = UserContext.Provider

/** The signed-in user, plus "today" in their own timezone. */
export function useUser() {
  const user = use(UserContext)
  if (!user) throw new Error('useUser needs a UserProvider')
  return { ...user, today: localDay(user.timezone) }
}
