/** Time keeping without any browser API, so that it can be tested. All times are in milliseconds. */

// A tick comes every 30 seconds. A longer gap means the computer slept, and is not time spent.
export const MAX_GAP = 90_000
const KEEP_DAYS = 14

/** "https://www.Example.com/page" and "example.com" both become "example.com"; null when it is no site. */
export function siteName(input) {
  const text = input.trim().toLowerCase()
  try {
    const { protocol, hostname } = new URL(text.includes('://') ? text : `https://${text}`)
    const name = hostname.replace(/^www\./, '')
    return /^https?:$/.test(protocol) && /^([a-z0-9-]+\.)+[a-z][a-z0-9-]*$/.test(name) ? name : null
  } catch {
    return null
  }
}

/** The chosen site that an address belongs to. Subdomains count for their site; the longest name wins. */
export function matchSite(url, sites) {
  const { protocol, hostname } = URL.canParse(url ?? '') ? new URL(url) : { protocol: '', hostname: '' }
  if (!/^https?:$/.test(protocol)) return null
  return sites.filter((site) => hostname === site || hostname.endsWith(`.${site}`)).sort((a, b) => b.length - a.length)[0] ?? null
}

export function localDay(time) {
  const date = new Date(time)
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()].map((n) => String(n).padStart(2, '0')).join('-')
}

/**
 * Add the time since the last tick to the site that was open, then remember the one that is open now.
 * @param {{ current?: { site: string, since: number } | null, totals?: Record<string, { day: string, site: string, started: number, spent: number, sent: number }> }} state
 * @param {string | null} site
 * @param {number} now
 */
export function advance({ current = null, totals = {} }, site, now) {
  const next = { ...totals }
  const spent = current ? Math.min(now - current.since, MAX_GAP) : 0
  if (spent > 0) {
    const day = localDay(now)
    const key = `${day}:${current.site}`
    const entry = next[key] ?? { day, site: current.site, started: now - spent, spent: 0, sent: 0 }
    next[key] = { ...entry, spent: entry.spent + spent }
  }
  return { current: site ? { site, since: now } : null, totals: next }
}

const seconds = (ms) => Math.round(ms / 1000)

/** What the server does not know yet. Totals are sent again under the same id, so a repeated or lost
 *  request never counts twice. */
export function pending(totals, installation) {
  return Object.entries(totals)
    .filter(([, entry]) => seconds(entry.spent) > seconds(entry.sent))
    .map(([key, entry]) => ({
      key,
      spent: entry.spent,
      activity: {
        id: `${installation}:${key}`, title: entry.site, type: 'page_visit', url: `https://${entry.site}/`,
        occurred_at: new Date(entry.started).toISOString(), duration_seconds: seconds(entry.spent),
      },
    }))
}

export function markSent(totals, items) {
  const next = { ...totals }
  for (const { key, spent } of items) if (next[key]) next[key] = { ...next[key], sent: spent }
  return next
}

/** Forget finished days that were sent, and anything too old to still be delivered. */
export function prune(totals, now) {
  const today = localDay(now)
  const oldest = localDay(now - KEEP_DAYS * 86_400_000)
  return Object.fromEntries(Object.entries(totals).filter(([, e]) => e.day >= today || (e.day >= oldest && seconds(e.spent) > seconds(e.sent))))
}
