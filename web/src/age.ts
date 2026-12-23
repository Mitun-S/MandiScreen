/** Today in India as 2026-12-23, whatever the phone's own time zone. */
export const indiaToday = (now = new Date()) => now.toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' })

/** Whole days from a price's date to a day. */
export const daysBetween = (date: string, day: string) => Math.max(0, Math.round((Date.parse(day) - Date.parse(date)) / 86_400_000))

/**
 * The saved pages count a price's age from the newest price in the file, so a page that was not refreshed for a week
 * would call week-old prices new. The age people see is counted from today.
 */
export const agedToday = <T extends { markets: { date: string; daysOld: number }[] }>(page: T, today = indiaToday()): T => ({
  ...page,
  markets: page.markets.map((m) => ({ ...m, daysOld: daysBetween(m.date, today) })),
})
