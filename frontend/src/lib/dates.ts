/** Dates from the API are plain "YYYY-MM-DD" strings in the user's timezone. They are handled as
 *  UTC midnights here, so the browser's own timezone can never shift a day. */

const DAY = 86_400_000

export const toDate = (day: string) => new Date(`${day}T00:00:00Z`)
export const toDay = (date: Date) => date.toISOString().slice(0, 10)
export const addDays = (day: string, count: number) => toDay(new Date(toDate(day).getTime() + count * DAY))
export const daysBetween = (from: string, to: string) => Math.round((toDate(to).getTime() - toDate(from).getTime()) / DAY)
/** 0 is Monday, like in the API. */
export const weekday = (day: string) => (toDate(day).getUTCDay() + 6) % 7
export const weekStart = (day: string) => addDays(day, -weekday(day))
export const monthStart = (day: string) => `${day.slice(0, 7)}-01`
export const addMonths = (day: string, count: number) => {
  const date = toDate(monthStart(day))
  date.setUTCMonth(date.getUTCMonth() + count)
  return toDay(date)
}
export const monthEnd = (day: string) => addDays(addMonths(day, 1), -1)

const parts = (instant: Date, zone: string) =>
  Object.fromEntries(
    new Intl.DateTimeFormat('en-CA', {
      timeZone: zone, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
    })
      .formatToParts(instant)
      .map((p) => [p.type, p.value]),
  )

export const localDay = (zone: string, instant = new Date()) => {
  const p = parts(instant, zone)
  return `${p.year}-${p.month}-${p.day}`
}

export const localTime = (zone: string, instant: Date | string = new Date()) => {
  const p = parts(new Date(instant), zone)
  return `${p.hour}:${p.minute}`
}

/** Turn "2026-03-10T21:30" typed in the user's timezone into an ISO instant. */
export const zonedToIso = (local: string, zone: string) => {
  const wall = new Date(`${local}:00Z`).getTime()
  const offsetAt = (instant: number) => {
    const p = parts(new Date(instant), zone)
    return Date.parse(`${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}:00Z`) - Math.floor(instant / 60_000) * 60_000
  }
  const guess = wall - offsetAt(wall)
  return new Date(wall - offsetAt(guess)).toISOString()
}

export const formatDay = (day: string, options: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short', year: 'numeric' }) =>
  new Intl.DateTimeFormat('en-GB', { ...options, timeZone: 'UTC' }).format(toDate(day))

export const formatInstant = (value: string | null | undefined, zone: string) =>
  value
    ? new Intl.DateTimeFormat('en-GB', {
        timeZone: zone, day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
      }).format(new Date(value))
    : 'Never'

/** Two most significant units, matching what the bot shows. */
export const formatDuration = (seconds: number | null | undefined) => {
  if (seconds == null) return '–'
  const days = Math.floor(seconds / 86_400)
  const hours = Math.floor((seconds % 86_400) / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  if (days) return `${days} day${days === 1 ? '' : 's'} ${hours} h`
  if (hours) return `${hours} h ${String(minutes).padStart(2, '0')} min`
  return minutes ? `${minutes} min` : `${Math.floor(seconds)} s`
}

export const clock = (value: string | null | undefined) => (value ? value.slice(0, 5) : '')
export const minutesOf = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3, 5))

const pad = (value: number) => String(value).padStart(2, '0')
/** A running clock such as "3 d 04:01:01". */
export const ticking = (total: number) => {
  const seconds = Math.max(0, Math.floor(total))
  const days = Math.floor(seconds / 86_400)
  const time = `${pad(Math.floor((seconds % 86_400) / 3600))}:${pad(Math.floor((seconds % 3600) / 60))}:${pad(seconds % 60)}`
  return days ? `${days} d ${time}` : time
}
