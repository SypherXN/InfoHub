import type { ModulePageProps } from './registry'

export default function UnsupportedModulePage({ moduleId }: ModulePageProps) {
  return (
    <div className="page">
      <header className="page-header">
        <h1>Unsupported module</h1>
      </header>
      <div className="card empty">
        <p>
          Module <code>{moduleId || 'unknown'}</code> is enabled, but this PWA build has no matching React page.
        </p>
        <p className="muted">Add a purpose-built page under <code>web/src/module-pages/</code> and register it.</p>
      </div>
    </div>
  )
}
