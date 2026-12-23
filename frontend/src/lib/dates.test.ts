import { describe, expect, it } from 'vitest'
import { addDays, addMonths, formatDuration, localDay, monthEnd, ticking, weekStart, zonedToIso } from './dates'

describe('dates', () => {
  it('moves across months and years', () => {
    expect(addDays('2026-12-31', 1)).toBe('2027-01-01')
    expect(addMonths('2026-01-31', 1)).toBe('2026-02-01')
    expect(monthEnd('2028-02-10')).toBe('2028-02-29')
    expect(weekStart('2026-03-15')).toBe('2026-03-09')
  })

  it("uses the user's day, not the UTC day", () => {
    expect(localDay('Asia/Tashkent', new Date('2026-03-09T20:30:00Z'))).toBe('2026-03-10')
    expect(localDay('UTC', new Date('2026-03-09T20:30:00Z'))).toBe('2026-03-09')
  })

  it('converts typed times, also around a clock change', () => {
    expect(zonedToIso('2026-03-10T01:30', 'Asia/Tashkent')).toBe('2026-03-09T20:30:00.000Z')
    expect(zonedToIso('2026-03-29T01:30', 'Europe/Berlin')).toBe('2026-03-29T00:30:00.000Z')
    expect(zonedToIso('2026-03-29T03:30', 'Europe/Berlin')).toBe('2026-03-29T01:30:00.000Z')
  })

  it('formats uptime like the bot', () => {
    expect([null, 45, 600, 7620, 86_400].map(formatDuration)).toEqual(['–', '45 s', '10 min', '2 h 07 min', '1 day 0 h'])
  })
})

it('running time keeps counting past a day', () => {
  expect(ticking(0)).toBe('00:00:00')
  expect(ticking(3_725.9)).toBe('01:02:05')
  expect(ticking(3 * 86_400 + 4 * 3600 + 61)).toBe('3 d 04:01:01')
})
