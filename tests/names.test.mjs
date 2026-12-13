import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { mandiId } from '../web/src/names.ts'

test('every spelling of a mandi gets one id (same cases as the Python pipeline)', () => {
  for (const [name, id] of JSON.parse(readFileSync(new URL('./names.json', import.meta.url), 'utf8')))
    assert.equal(mandiId(name), id, name)
})
