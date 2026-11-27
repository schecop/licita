// The demo's clock. The server can pin "today" (LICITA_TODAY: the saved analyses were run on
// 21 Nov), so deadlines read as on that day. Two kinds of time follow from it:
// - world dates (a tender's deadline) are shown as they are;
// - event times (a search, a stage change, the trash) happen now, in real time, and are moved by
//   the same whole days into the demo's calendar, so "today" and "last search" agree.

const DAY = 86_400_000
let offsetDays = 0
let pinnedDay: string | null = null

export function setToday(d: string | null, now: Date = new Date()) {
  pinnedDay = d
  if (!d) {
    offsetDays = 0
    return
  }
  const pinned = new Date(`${d}T00:00:00`)
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  offsetDays = Math.round((pinned.getTime() - midnight.getTime()) / DAY)
}

/** The day the server pins (YYYY-MM-DD), or null when the app runs on the real date. */
export function getPinned(): string | null {
  return pinnedDay
}

/** Now, in the demo's calendar (keeps the time of day, so the greeting is right). */
export function getToday(): Date {
  return new Date(Date.now() + offsetDays * DAY)
}

/** An event that happened in real time, moved into the demo's calendar. */
export function shifted(v: string | null | undefined): string | null {
  if (!v) return null
  const t = new Date(v).getTime()
  return Number.isNaN(t) ? v : new Date(t + offsetDays * DAY).toISOString()
}
