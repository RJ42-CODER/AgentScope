import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import { ErrorBoundary } from './components/ErrorBoundary'
import './index.css'

// Mount the React application inside an ErrorBoundary with a clean fallback if #root fails.
const container = document.getElementById('root')
try {
  if (!container) throw new Error('Root mount container #root is missing.')
  createRoot(container).render(
    <StrictMode>
      <ErrorBoundary>
        <App />
      </ErrorBoundary>
    </StrictMode>,
  )
} catch (err) {
  if (container) {
    container.textContent = err instanceof Error ? err.message : 'Unable to mount AgentScope UI.'
  }
}
