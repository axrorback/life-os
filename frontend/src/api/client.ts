import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

/** Response fields with a default are optional in the schema, but the API always sends them. */
type Full<T> = T extends (infer U)[] ? Full<U>[] : T extends object ? { [K in keyof T]-?: Full<Exclude<T[K], undefined>> } : T
export type Schema<K extends keyof components['schemas']> = Full<components['schemas'][K]>

export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly status: number,
    readonly details: Record<string, string[]> | null,
  ) {
    super(message)
  }
}

const AUTH = '/api/v1/accounts/auth'
const COOKIE_HEADERS = { 'X-Requested-With': 'mylifeos' }

// The access token lives in memory only. The refresh token is an HttpOnly cookie that scripts cannot read.
let accessToken: string | null = null
let refreshing: Promise<boolean> | null = null
let onSignedOut = () => {}

export const setSignedOutHandler = (handler: () => void) => {
  onSignedOut = handler
}

/** Launch data that Telegram puts in the URL when the site is opened as a Mini App. */
const telegramInitData = new URLSearchParams(window.location.hash.slice(1)).get('tgWebAppData')
export const isMiniApp = telegramInitData !== null

async function requestAccess(path: string, init: RequestInit) {
  const response = await fetch(`${AUTH}/${path}/`, { method: 'POST', credentials: 'same-origin', ...init })
  if (!response.ok) throw await toError(response)
  accessToken = ((await response.json()) as { access: string }).access
}

const postJson = (path: string, body: unknown) =>
  requestAccess(path, { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

export const signIn = (email: string, password: string) => postJson('login', { email, password })

export const adoptToken = (token: string) => {
  accessToken = token
}

/** One tab at a time: another tab must wait until the new cookie is stored, or it would send the
 *  used token. Locks need HTTPS or localhost; without them the tabs simply do not wait. */
const exclusively = (run: () => Promise<void>): Promise<void> =>
  navigator.locks ? navigator.locks.request('mylifeos-refresh', run) : run()

/** Renew the session. Parallel callers share one request, because refresh tokens are single use. */
export function restoreSession(): Promise<boolean> {
  refreshing ??= exclusively(() => requestAccess('refresh', { headers: COOKIE_HEADERS }))
    .catch(() => {
      if (!telegramInitData) throw new Error('signed out')
      return postJson('telegram-webapp', { init_data: telegramInitData })
    })
    .then(
      () => true,
      () => false,
    )
    .finally(() => {
      refreshing = null
    })
  return refreshing
}

export async function signOut() {
  await fetch(`${AUTH}/logout/`, { method: 'POST', credentials: 'same-origin', headers: COOKIE_HEADERS })
  accessToken = null
}

async function authorizedFetch(request: Request): Promise<Response> {
  const send = (source: Request) => {
    const headers = new Headers(source.headers)
    if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`)
    return fetch(new Request(source, { headers }))
  }
  const response = await send(request.clone())
  if (response.status !== 401) return response
  if (await restoreSession()) return send(request)
  accessToken = null
  onSignedOut()
  return response
}

export const api = createClient<paths>({ baseUrl: window.location.origin, fetch: authorizedFetch })

async function toError(response: Response, body?: unknown): Promise<ApiError> {
  const data = (body ?? (await response.json().catch(() => null))) as { error?: { message: string; code: string; details: never } } | null
  const error = data?.error
  if (error) return new ApiError(error.message, error.code, response.status, error.details)
  const message = response.status === 413 ? 'The file is too large.' : 'The server had a problem. Please try again.'
  return new ApiError(message, 'server_error', response.status, null)
}

/** Resolve to the response body, or throw an ApiError that carries a message for the user. */
export async function call<T>(request: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<Full<T>> {
  let result
  try {
    result = await request
  } catch {
    throw new ApiError('The server cannot be reached. Check your connection.', 'network', 0, null)
  }
  if (!result.response.ok) throw await toError(result.response, result.error)
  return result.data as Full<T>
}

/** Renew the token before a large upload: it is checked only after the last byte has arrived. */
const LARGE = 20 * 1024 * 1024

/** Upload one file. fetch() cannot report progress, so this uses XMLHttpRequest. */
export async function uploadFile(file: File, folder: string | null, onProgress: (share: number) => void): Promise<Schema<'File'>> {
  const form = new FormData()
  form.append('file', file)
  if (folder) form.append('folder', folder)
  const send = () => new Promise<Response>((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('POST', '/api/v1/files/')
    if (accessToken) request.setRequestHeader('Authorization', `Bearer ${accessToken}`)
    request.upload.onprogress = (event) => event.lengthComputable && onProgress(event.loaded / event.total)
    request.onload = () => resolve(new Response(request.responseText, { status: request.status }))
    request.onerror = () => reject(new ApiError('The upload was interrupted. Check your connection.', 'network', 0, null))
    request.send(form)
  })
  if (file.size > LARGE) await restoreSession()
  let response = await send()
  if (response.status === 401 && (await restoreSession())) response = await send()
  if (response.status === 401) onSignedOut()
  if (!response.ok) throw await toError(response)
  return (await response.json()) as Schema<'File'>
}

/** Files need the Authorization header too, so they are fetched and then handed to the browser. */
export async function downloadFile(path: string, filename: string) {
  const response = await authorizedFetch(new Request(new URL(path, window.location.origin)))
  if (!response.ok) throw await toError(response)
  const url = URL.createObjectURL(await response.blob())
  const link = Object.assign(document.createElement('a'), { href: url, download: filename })
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}
