import { expect, test } from 'vitest'
import { MAX_GAP, advance, markSent, matchSite, pending, prune, siteName } from '../../extension/tracker.js'

const start = new Date(2026, 2, 10, 12).getTime()
const day = '2026-03-10'

test('site names', () => {
  expect(siteName(' https://www.GitHub.com/axror?tab=x ')).toBe('github.com')
  expect(siteName('docs.python.org')).toBe('docs.python.org')
  for (const bad of ['', 'localhost', 'chrome://settings', 'a b.com', '*.com', '1.2.3.4']) expect(siteName(bad)).toBeNull()
})

test('only chosen sites match', () => {
  const sites = ['google.com', 'docs.google.com']
  expect(matchSite('https://docs.google.com/d/1', sites)).toBe('docs.google.com')
  expect(matchSite('https://mail.google.com/', sites)).toBe('google.com')
  for (const url of ['https://notgoogle.com/', 'https://google.com.evil.io/', 'chrome://newtab', undefined]) expect(matchSite(url, sites)).toBeNull()
})

test('time goes to the site that was open, and sleep does not count', () => {
  let state = advance({}, 'a.com', start)
  state = advance(state, 'b.com', start + 20_000)
  state = advance(state, 'b.com', start + 50_000)
  state = advance(state, null, start + 8 * 3_600_000)
  state = advance(state, 'a.com', start + 9 * 3_600_000)
  expect(state.totals[`${day}:a.com`].spent).toBe(20_000)
  expect(state.totals[`${day}:b.com`].spent).toBe(30_000 + MAX_GAP)
  expect(state.totals[`${day}:a.com`].started).toBe(start)
})

test('a total keeps its id while it grows, and is not sent twice unchanged', () => {
  let state = advance(advance({}, 'a.com', start), 'a.com', start + 30_000)
  const first = pending(state.totals, 'i1')
  expect(first[0].activity).toMatchObject({ id: `i1:${day}:a.com`, duration_seconds: 30, title: 'a.com' })
  state = { ...state, totals: markSent(state.totals, first) }
  expect(pending(state.totals, 'i1')).toEqual([])
  state = advance(state, null, start + 60_000)
  expect(pending(state.totals, 'i1')[0].activity).toMatchObject({ id: `i1:${day}:a.com`, duration_seconds: 60 })
})

test('finished days are dropped only after they were sent', () => {
  const { totals } = advance(advance({}, 'a.com', start), null, start + 30_000)
  const tomorrow = start + 86_400_000
  expect(Object.keys(prune(totals, tomorrow))).toHaveLength(1)
  expect(prune(markSent(totals, pending(totals, 'i')), tomorrow)).toEqual({})
  expect(prune(totals, start + 30 * 86_400_000)).toEqual({})
})
