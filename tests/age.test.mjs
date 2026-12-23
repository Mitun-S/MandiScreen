// A price's age is counted from today in India, not from the day the page was made (web/src/age.ts).
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { agedToday, daysBetween, indiaToday } from '../web/src/age.ts'

test('the day is India’s, also just after midnight there', () => {
  assert.equal(indiaToday(new Date('2026-12-23T18:29:00Z')), '2026-12-23')
  assert.equal(indiaToday(new Date('2026-12-23T18:31:00Z')), '2026-12-24')
})

test('days are counted over a new year, and never below zero', () => {
  assert.equal(daysBetween('2026-12-30', '2027-01-02'), 3)
  assert.equal(daysBetween('2026-12-24', '2026-12-23'), 0)
})

test('a page that was not refreshed shows its prices getting older', () => {
  const page = { asOf: '2026-12-15', markets: [{ id: 'a', date: '2026-12-15', daysOld: 0 }, { id: 'b', date: '2026-12-10', daysOld: 5 }] }
  assert.deepEqual(agedToday(page, '2026-12-23').markets.map((m) => m.daysOld), [8, 13])
  assert.equal(page.markets[0].daysOld, 0, 'the loaded file itself is not changed')
})
