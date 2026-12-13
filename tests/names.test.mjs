import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { marketKey } from '../web/src/names.ts'

const CODE = { 'Tamil Nadu': 'TN', Kerala: 'KL', Keralam: 'KL', Karnataka: 'KA', 'Andhra Pradesh': 'AP', Telangana: 'TS', Maharashtra: 'MH' }

test('every spelling of a market gets one key (same cases as the Python pipeline)', () => {
  for (const [state, name, key] of JSON.parse(readFileSync(new URL('./names.json', import.meta.url), 'utf8')))
    assert.equal(marketKey(name, CODE[state]), key, `${state}: ${name}`)
})
