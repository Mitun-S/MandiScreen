// The seven language files: same texts, same blanks, and every text the code asks for exists.
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { test } from 'node:test'

const web = resolve(import.meta.dirname, '../web/src')
const read = (lang) => JSON.parse(readFileSync(join(web, `i18n/${lang}.json`), 'utf8'))
const blanks = (text) => (text.match(/\{\w+\}/g) ?? []).sort().join()
const english = read('en')

for (const lang of ['ta', 'hi', 'mr', 'te', 'kn', 'ml'])
  test(`${lang} has every text with the same blanks`, () => {
    const mine = read(lang)
    assert.deepEqual(Object.keys(mine).sort(), Object.keys(english).sort())
    for (const [key, text] of Object.entries(english)) {
      assert.ok(mine[key].trim(), key)
      assert.equal(blanks(mine[key]), blanks(text), key)
    }
  })

test('every text the code names exists', () => {
  const code = readdirSync(web).filter((f) => /\.tsx?$/.test(f)).map((f) => readFileSync(join(web, f), 'utf8')).join('\n')
  const asked = [...code.matchAll(/\b(?:t|rich)\('([\w.]+)'/g)].map((m) => m[1])
  assert.ok(asked.length > 100)
  assert.deepEqual([...new Set(asked)].filter((k) => !(k in english)), [])
})
