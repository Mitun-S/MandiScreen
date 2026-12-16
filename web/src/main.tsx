import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// Each file only declares fonts for its own script, so a browser downloads Tamil, Telugu and so on only when a page uses them.
import '@fontsource-variable/anek-latin'
import '@fontsource-variable/anek-tamil'
import '@fontsource-variable/anek-devanagari'
import '@fontsource-variable/anek-telugu'
import '@fontsource-variable/anek-kannada'
import '@fontsource-variable/anek-malayalam'
import './index.css'
import App from './App'
import { LanguageProvider } from './LanguageProvider'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <LanguageProvider>
      <App />
    </LanguageProvider>
  </StrictMode>,
)

// Keep the last prices on the phone, so the app opens without a connection.
if ('serviceWorker' in navigator && import.meta.env.PROD) addEventListener('load', () => navigator.serviceWorker.register('/sw.js').catch(() => {}))
