// The bill check: the sums, and a rules file where every "not yours to pay" points to an official text.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { test } from 'node:test'
import { checkBill, CUTS, NO_CUTS, notYours, wrongSum } from '../web/src/billsum.ts'

const read = (path) => JSON.parse(readFileSync(resolve(import.meta.dirname, '../web/src', path), 'utf8'))
const law = read('charges.json')
const english = read('i18n/en.json')
const bill = (more = {}, cuts = {}) => ({ weight: 1200, price: 1600, brought: 0, paid: 0, ...more, cuts: { ...NO_CUTS, ...cuts } })
const MH = law.states.MH.wholesale

test('the sum: weight x price, every cut taken off once', () => {
  const got = checkBill(bill({ paid: 17000 }, { commission: 1152, fee: 192, loading: 300, weighing: 100, own: 400 }), MH)
  assert.equal(got.gross, 19200)
  assert.equal(got.due, 19200 - 1152 - 192 - 300 - 100 - 400)
  assert.equal(got.missing, got.due - 17000)
  assert.equal(got.back, 1152 + 192, 'commission and market fee are the buyer\'s in Maharashtra')
  assert.equal(got.ask, 400, 'loading and weighing are not known there; the lorry is not judged')
  assert.deepEqual(got.lines.map((l) => l.cut), ['commission', 'fee', 'loading', 'weighing', 'own'])
})

test('zero in hand, and paying to sell', () => {
  // Paithan, May 2026: 12 quintals sold and nothing taken home.
  assert.equal(checkBill(bill({ price: 100 }, { loading: 700, own: 500 }), MH).due, 0)
  assert.equal(checkBill(bill({ price: 100 }, { loading: 700, own: 501 }), MH).due, -1)
})

test('nothing to check without a weight and a price', () => {
  assert.equal(checkBill(bill({ weight: 0 }), MH), null)
  assert.equal(checkBill(bill({ price: 0 }), MH), null)
})

test('weight that disappeared is shown as a cut, and not taken off the sum twice', () => {
  const got = checkBill(bill({ brought: 1260 }), MH)
  assert.deepEqual([got.gross, got.due, got.back], [19200, 19200, 960])
  assert.deepEqual([got.lines[0].cut, got.lines[0].kg, got.lines[0].status], ['cut', 60, 'no'])
  assert.equal(checkBill(bill({ brought: 1100 }), MH).lines.length, 0, 'less than on the bill is no loss')
})

test('a few rupees of rounding are no wrong sum', () => {
  assert.deepEqual([null, 0, 5, -5, 6, -6].map(wrongSum), [0, 0, 0, 0, 1, -1])
})

test('without a rule nothing is called wrong', () => {
  const all = Object.fromEntries(CUTS.map((c) => [c, 10]))
  const got = checkBill(bill({}, all), {})
  assert.deepEqual([got.back, got.ask], [0, 70])
  assert.ok(got.lines.every((l) => l.status === (l.cut === 'own' ? 'own' : 'unknown')))
})

test('every rule but "unknown" names an official text with an address, and what it says', () => {
  assert.match(law.checked, /^\d{4}-\d\d-\d\d$/)
  assert.deepEqual(Object.keys(law.states).sort(), ['AP', 'KA', 'KL', 'MH', 'TN', 'TS'])
  const source = (id) => {
    const s = law.sources[id]
    assert.ok(s, id)
    const act = s.in ? law.sources[s.in] : s
    assert.ok(act.title && /^https:\/\//.test(s.url ?? act.url), id)
    return s
  }
  for (const [name, state] of Object.entries(law.states)) {
    for (const id of [state.source, state.disputes, state.payNow, state.desk?.source]) if (id) source(id)
    for (const kind of ['wholesale', 'farmers']) {
      if (!state[kind]) continue
      assert.deepEqual(Object.keys(state[kind]).sort(), CUTS.filter((c) => c !== 'own').sort(), `${name} ${kind}`)
      for (const [cut, [status, id]] of Object.entries(state[kind])) {
        assert.ok(`bill.is.${status}` in english, status)
        assert.equal(status === 'unknown', id === undefined, `${name} ${kind} ${cut}`)
        if (id) assert.ok(source(id).says, id)
      }
    }
  }
  for (const c of CUTS) assert.ok(`bill.${c}` in english, c)
})

test('commission: the buyer pays in Maharashtra and Karnataka, the seller in Telangana, and Kerala is not known', () => {
  const status = (state) => checkBill(bill({}, { commission: 100 }), law.states[state].wholesale ?? {}).lines[0].status
  assert.deepEqual(['MH', 'KA', 'TS', 'AP', 'TN', 'KL'].map(status), ['buyer', 'buyer', 'seller', 'listed', 'unknown', 'unknown'])
  assert.ok(notYours('buyer') && !notYours('seller') && !notYours('listed') && !notYours('unknown'))
})
