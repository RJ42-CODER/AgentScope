import { Component, type ErrorInfo, type ReactNode } from 'react'

type Props = { children: ReactNode }
type State = { hasError: boolean; message: string }

/** Top-level error boundary preventing malformed trace payloads from blanking the UI. */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, message: '' }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error.message || 'Unexpected rendering error.' }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // Keep error details strictly in component state; never expose raw stack traces to the DOM.
    try {
      if (!this.state.message && error?.message) {
        this.setState({ hasError: true, message: `${error.message} (${info.componentStack ? 'UI' : 'App'})` })
      }
    } catch {
      // Ignore secondary errors during fallback state capture.
    }
  }

  render() {
    if (!this.state.hasError) return this.props.children
    return (
      <main className="grid min-h-screen place-items-center bg-[#09090b] p-6 text-zinc-100">
        <section className="metal-panel max-w-md rounded-2xl p-6 text-center">
          <h1 className="text-xl font-semibold">AgentScope recovered from an error</h1>
          <p className="mt-2 text-sm text-zinc-400">{this.state.message}</p>
          <button
            type="button"
            onClick={() => this.setState({ hasError: false, message: '' })}
            className="metal-chrome-btn mt-4 rounded-xl px-4 py-2 text-xs font-semibold"
          >
            Reload workspace
          </button>
        </section>
      </main>
    )
  }
}
