import type { ModulePageProps } from './registry'
import { timeAgo } from '../format'
import {
  capLine,
  collectOci,
  formatUsd,
  ociBadge,
  ociIsPayg,
  pickOci,
  pickOciAll,
  reclaimLabel,
  type OciCapRow,
  type OciInstance,
} from '../oci'

export { pickOci }

function pct(n?: number | null): string {
  if (n == null || Number.isNaN(n)) return '—'
  return `${Math.round(n)}%`
}

function shapeLine(inst: OciInstance): string {
  if (inst.shape?.includes('A1')) return `A1 Flex · ${inst.ocpus ?? '—'} OCPU / ${inst.memory_gb ?? '—'} GB`
  if (inst.shape === 'VM.Standard.E2.1.Micro') return 'E2 Micro · 1 GB'
  return inst.shape || 'shape'
}

function Cap({ label, row }: { label: string; row?: OciCapRow }) {
  const ok = row?.ok !== false
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className={`stat-value${ok ? '' : ' warn'}`}>{capLine(row)}</div>
    </div>
  )
}

function Stat({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className={`stat-value${warn ? ' warn' : ''}`}>{value}</div>
    </div>
  )
}

export default function OciPage({ hosts, onOpenHost, onSelectHost }: ModulePageProps) {
  const rolled = collectOci(hosts)
  const rows = pickOciAll(hosts)
  const data = rolled?.data
  const badge = data ? ociBadge(data, rolled?.quality) : null
  const approx = !!(data?.approximate || data?.cost?.skipped)
  const payg = ociIsPayg(data)
  const openHost = onOpenHost || onSelectHost

  return (
    <div className="page">
      <header className="page-header">
        <h1>OCI</h1>
        <p className="muted">
          {[data?.home_region, data?.payg ? 'PAYG' : '', approx ? 'local IMDS' : '']
            .filter(Boolean)
            .join(' · ') || 'Always Free caps and VM reclaim shape'}
        </p>
      </header>

      {!rolled && (
        <div className="card empty">Enable the oci module on each OCI VM (rusttools-a1 and homebot).</div>
      )}

      {data && (
        <div className={`card ts-card ${rolled?.stale ? 'stale' : ''}`} style={{ marginBottom: 12 }}>
          <div className="card-title-row">
            <strong>Tenancy</strong>
            <span className={`badge ${rolled?.stale ? 'warn' : badge?.tone}`}>{badge?.label}</span>
          </div>
          <div className="ts-stats">
            <Cap label="Ampere OCPU" row={data.caps?.a1_ocpu} />
            <Cap label="Ampere RAM" row={data.caps?.a1_gb} />
            <Cap label="E2 Micro" row={data.caps?.e2_micro} />
            <Cap label="Block disk" row={data.caps?.block_gb} />
            {!approx && <Cap label="Backups" row={data.caps?.volume_backups} />}
            <Stat
              label="This month"
              value={approx && !data.cost?.billed ? 'budget email' : formatUsd(data.cost?.month_usd)}
              warn={!!data.cost?.billed}
            />
            <Stat
              label="Idle reclaim"
              value={payg ? 'PAYG' : reclaimLabel(data.reclaim?.worst)}
              warn={!payg && (data.reclaim?.worst === 'likely' || data.reclaim?.worst === 'possible')}
            />
          </div>
          <div className="muted small ts-card-meta">
            {approx
              ? 'Caps are summed from VMs that report in. Cost is the OCI budget alert, not live billing.'
              : 'Usage API cost plus inventory vs published Always Free caps.'}
          </div>
        </div>
      )}

      <div className="card-grid">
        {rows.map(({ host, view }) => {
          const inst = ((view.data?.instances as OciInstance[] | undefined) || [])[0]
          const risk = inst?.reclaim?.risk
          const tone = view.stale || host.stale ? 'warn' : inst?.state === 'STOPPED' ? 'error' : 'ok'
          return (
            <button
              key={host.id}
              type="button"
              className={`card ts-card ${view.stale || host.stale ? 'stale' : ''}`}
              aria-label={`Open ${host.hostname}`}
              onClick={() => openHost(host.id)}
            >
              <div className="card-title-row">
                <strong>{inst?.name || host.hostname}</strong>
                <span className={`badge ${tone}`}>
                  {host.stale ? 'Stale' : inst?.state === 'STOPPED' ? 'Stopped' : inst?.state || 'Live'}
                </span>
              </div>
              <div className="muted small">{shapeLine(inst || {})}</div>
              <div className="ts-stats">
                <Stat
                  label="Reclaim"
                  value={payg && risk !== 'stopped' ? 'PAYG' : reclaimLabel(risk)}
                  warn={!payg && (risk === 'likely' || risk === 'possible')}
                />
                <Stat label="CPU p95" value={pct(inst?.reclaim?.cpu_p95)} />
                <Stat label="RAM p95" value={pct(inst?.reclaim?.memory_p95)} />
                <Stat label="Net p95" value={pct(inst?.reclaim?.network_percent)} />
                <Stat label="Region" value={inst?.region || data?.home_region || '—'} />
                <Stat label="Free shape" value={inst?.always_free_shape ? 'yes' : 'no'} warn={inst?.always_free_shape === false} />
              </div>
              <div className="muted small ts-card-meta">
                {[
                  view.stale ? `collector ${timeAgo(view.observed_at)}` : timeAgo(view.observed_at),
                  payg ? 'Idle reclaim does not apply' : '',
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </div>
            </button>
          )
        })}
      </div>
    </div>
  )
}
