import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/public-sans/400'
import '@fontsource/public-sans/500'
import '@fontsource/public-sans/600'
import '@fontsource/public-sans/700'
import '@fontsource/big-shoulders-display/700'
import '@fontsource/big-shoulders-display/800'
import './index.css'
import App from './App.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
