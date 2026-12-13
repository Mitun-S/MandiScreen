import { useEffect, useState } from 'react'
import Home from './Home'
import List from './List'
import Method from './Method'
import { day, load, type Snapshot } from './data'

const readHash = () => location.hash.replace(/^#\/?/, '').split('/')

/** A hash can hold broken escapes like %E0. Show it as it is instead of letting it blank the page. */
const decode = (text: string) => {
  try {
    return decodeURIComponent(text)
  } catch {
    return text
  }
}

export default function App() {
  const [route, setRoute] = useState(readHash)
  const [snap, setSnap] = useState<Snapshot | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const go = () => {
      setRoute(readHash())
      scrollTo(0, 0)
    }
    addEventListener('hashchange', go)
    load<Snapshot>('/data/mandis.json').then(setSnap).catch(() => setFailed(true))
    return () => removeEventListener('hashchange', go)
  }, [])

  const [page, id] = route
  const tab = page === 'all' || page === 'test' ? page : 'check'
  const link = (to: string, name: string, label: string) => (
    <a href={to} aria-current={tab === name ? 'page' : undefined}>{label}</a>
  )

  return (
    <>
      <header>
        <a className="logo" href="#/"><img src="/favicon.svg" alt="" width="28" height="28" />MandiScreen</a>
        <nav aria-label="Pages">
          {link('#/', 'check', 'Check a mandi')}
          {link('#/all', 'all', 'All mandis')}
          {link('#/test', 'test', 'How we tested it')}
        </nav>
      </header>
      {!snap ? (
        <main><p className="plot-wait" role="status">{failed ? 'Prices could not be loaded. Check your connection and reload the page.' : 'Loading prices'}</p></main>
      ) : tab === 'all' ? (
        <List snap={snap} />
      ) : tab === 'test' ? (
        <Method snap={snap} />
      ) : (
        <Home snap={snap} id={page === 'mandi' && id ? decode(id) : undefined} />
      )}
      {snap && (
        <footer>
          Prices: <a href={snap.source.url}>{snap.source.name}</a>, data.gov.in, under the {snap.source.licence}. Saved on {day(snap.asOf)}. Not affiliated with the Government of India.
        </footer>
      )}
    </>
  )
}
