import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { currentId, marketKey } from '../web/src/names.ts'

const CODE = { 'Tamil Nadu': 'TN', Kerala: 'KL', Keralam: 'KL', Karnataka: 'KA', 'Andhra Pradesh': 'AP', Telangana: 'TS', Maharashtra: 'MH' }

test('every spelling of a market gets one key (same cases as the Python pipeline)', () => {
  for (const [state, name, key] of JSON.parse(readFileSync(new URL('./names.json', import.meta.url), 'utf8')))
    assert.equal(marketKey(name, CODE[state]), key, `${state}: ${name}`)
})

test('links to a renamed market open the market it is now', () => {
  assert.equal(currentId('tomato-tn-arur'), 'tomato-tn-harur')
  assert.equal(currentId('mh-vashi-new-mumbai'), 'mh-mumbai-onion-potato-market')
  assert.equal(currentId('carrot-ap-vayalapadu'), 'carrot-ap-valmikipuram')
  for (const same of ['tomato-tn-karur', 'kl-palakkad-small', 'mh-lasalgaon', '', 'nonsense']) assert.equal(currentId(same), same)
})
