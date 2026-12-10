import { Component, type ReactNode } from 'react'

type Props = { children: ReactNode; pageId: string }
type State = { action: 'retry' | 'reload' | null }

export default class ErrorBoundary extends Component<Props, State> {
  state: State = { action: null }

  static getDerivedStateFromError(error: unknown): State {
    const detail = error instanceof Error ? `${error.name}: ${error.message}` : String(error)
    const chunkFailure = /ChunkLoadError|loading (?:CSS )?chunk \S+ failed|dynamically imported module|importing a module script failed|unable to preload CSS/i.test(detail)
    return { action: chunkFailure ? 'reload' : 'retry' }
  }

  componentDidUpdate(prevProps: Props) {
    if (this.state.action && prevProps.pageId !== this.props.pageId) {
      this.setState({ action: null })
    }
  }

  render() {
    const { action } = this.state
    if (!action) return this.props.children

    return (
      <div className="page">
        <div className="card">
          <strong role="alert">Could not open this page.</strong>
          <div className="btn-row">
            <button
              className="btn no-swipe"
              type="button"
              onClick={() => action === 'reload' ? window.location.reload() : this.setState({ action: null })}
            >
              {action === 'reload' ? 'Reload' : 'Retry'}
            </button>
          </div>
        </div>
      </div>
    )
  }
}
