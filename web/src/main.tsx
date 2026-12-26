import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App'
import { packedHost } from './data'
import { LanguageProvider } from './LanguageProvider'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <LanguageProvider>
      <App />
    </LanguageProvider>
  </StrictMode>,
)

// Keep the last prices on the phone, so the app opens without a connection.
if ('serviceWorker' in navigator && import.meta.env.PROD) {
  const keep = async () => {
    try {
      await navigator.serviceWorker.register(packedHost() ? '/sw.js?packed' : '/sw.js')
      const ready = await navigator.serviceWorker.ready
      // Hand over every file the page has loaded so far, and each later one as it arrives, so losing signal seconds after
      // the first visit still leaves a complete copy.
      new PerformanceObserver((list) => ready.active?.postMessage(list.getEntries().map((r) => r.name))).observe({ type: 'resource', buffered: true })
      // The other two pages and the bill check, so they open without a connection too. A little later: the chart on this page comes first.
      await new Promise((ok) => setTimeout(ok, 1500))
      await Promise.all([import('./MapPage'), import('./How'), import('./Bill')])
    } catch {
      // No offline copy, but the app works.
    }
  }
  // Unpacked code (deploy/hf_static.py) can start after the page's load event, which would then never come.
  if (document.readyState === 'complete') void keep()
  else addEventListener('load', keep)
}
