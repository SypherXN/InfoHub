import { Fragment, useEffect, useMemo, useState } from 'react'
import { client, type HistorySample } from '../api'
import type { ModulePageProps } from './registry'
import { metricNumber, formatBytes, formatUptime, hostOSLabel, pickGpuTemp, timeAgo, hostState } from '../format'
import { extractTailscale } from '../tailscale'
import { SpeedtestSection, speedtestEnabled } from './SpeedtestPage'
import { formatLatencyMs, hostLatency, latencyTargetLine } from '../networkLatency'
import { hostServices, servicesBadge, servicesVisible } from '../services'
import { loadStat, swapStat } from '../hostPressure'
import { hostIPChanges, ipChangeIsRecent, ipChangeLine } from '../ipChange'
import { ChartSyncGroup, SimpleChartCard, chartGridClass, historyChartPoint } from '../SyncedCharts'
import { hardwareRows } from '../hardware'
import { downsampleHistory, HISTORY_CHART_POINTS } from '../historySamples'
import { diskHealthBadge, diskHealthVisible, diskIsFailed, diskLine, hostDiskHealth } from '../diskHealth'
import { expiryBadge, expiryLine, expiryVisible, hostExpiry } from '../expiry'

const HISTORY_7D = 168
const AXIS_7D: Intl.DateTimeFormatOptions = {
  month: 'numeric',
  day: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
}

type TempEntry = {
  key?: string
  celsius?: number
  high?: number
  critical?: number
}

type NetworkState = {
  local_ipv4?: string
  local_ipv6?: string
  public_ip?: string
  tailscale_ip?: string
}

export default function SystemPage({ hosts, selectedHostId, onSelectHost }: ModulePageProps) {
  const host = hosts.find((h) => h.id === selectedHostId) || hosts[0]
  const [cpuHistory, setCpuHistory] = useState<HistorySample[]>([])
  const [memHistory, setMemHistory] = useState<HistorySample[]>([])
  const [cpuTempHistory, setCpuTempHistory] = useState<HistorySample[]>([])
  const [gpuTempHistory, setGpuTempHistory] = useState<HistorySample[]>([])
  const [gpuUsageHistory, setGpuUsageHistory] = useState<HistorySample[]>([])

  useEffect(() => {
    if (!host) return
    let cancelled = false
    ;(async () => {
      try {
        const [cpu, mem, cpuTempHist, gpuTempHist, gpuUsageHist] = await Promise.all([
          client.history(host.id, 'cpu.usage_percent', HISTORY_7D),
          client.history(host.id, 'mem.used_percent', HISTORY_7D),
          loadTempHistory(host.id, 'temp.cpu_celsius'),
          loadTempHistory(host.id, 'temp.gpu_celsius'),
          loadOptionalHistory(host.id, 'gpu.usage_percent'),
        ])
        if (!cancelled) {
          setCpuHistory(cpu.samples)
          setMemHistory(mem.samples)
          setCpuTempHistory(cpuTempHist)
          setGpuTempHistory(gpuTempHist)
          setGpuUsageHistory(gpuUsageHist)
        }
      } catch {
        if (!cancelled) {
          setCpuHistory([])
          setMemHistory([])
          setCpuTempHistory([])
          setGpuTempHistory([])
          setGpuUsageHistory([])
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [host?.id])

  if (!host) {
    return (
      <div className="page">
        <header className="page-header"><h1>System</h1></header>
        <div className="card empty">Enroll an agent to see telemetry</div>
      </div>
    )
  }

  const chartCpu = useMemo(
    () =>
      downsampleHistory(cpuHistory, HISTORY_CHART_POINTS).map((s) =>
        historyChartPoint(s.observed_at, s.value, AXIS_7D),
      ),
    [cpuHistory],
  )
  const chartMem = useMemo(
    () =>
      downsampleHistory(memHistory, HISTORY_CHART_POINTS).map((s) =>
        historyChartPoint(s.observed_at, s.value, AXIS_7D),
      ),
    [memHistory],
  )
  const chartCpuTemp = useMemo(
    () =>
      downsampleHistory(cpuTempHistory, HISTORY_CHART_POINTS).map((s) =>
        historyChartPoint(s.observed_at, s.value, AXIS_7D),
      ),
    [cpuTempHistory],
  )
  const chartGpuTemp = useMemo(
    () =>
      downsampleHistory(gpuTempHistory, HISTORY_CHART_POINTS).map((s) =>
        historyChartPoint(s.observed_at, s.value, AXIS_7D),
      ),
    [gpuTempHistory],
  )
  const chartGpuUsage = useMemo(
    () =>
      downsampleHistory(gpuUsageHistory, HISTORY_CHART_POINTS).map((s) =>
        historyChartPoint(s.observed_at, s.value, AXIS_7D),
      ),
    [gpuUsageHistory],
  )

  const cpuTemp = metricNumber(host.latest, 'temp.cpu_celsius')
  const gpuMetric = metricNumber(host.latest, 'temp.gpu_celsius')
  const gpuUsage = metricNumber(host.latest, 'gpu.usage_percent')
  const maxTemp = metricNumber(host.latest, 'temp.max_celsius')
  const displayTemp = cpuTemp
  const state = hostState(host.latest)
  const cpuSource = typeof state?.cpu_source === 'string' ? String(state.cpu_source) : ''
  const cpuSensor = typeof state?.temp_cpu_sensor === 'string' ? String(state.temp_cpu_sensor) : ''
  const gpuSensor = typeof state?.temp_gpu_sensor === 'string' ? String(state.temp_gpu_sensor) : ''
  const temps = (Array.isArray(state?.temperatures) ? state!.temperatures : []) as TempEntry[]
  const gpuFromSensors = pickGpuTemp(temps)
  const gpuTemp = gpuMetric ?? gpuFromSensors?.celsius ?? null
  const gpuLabel = gpuSensor || gpuFromSensors?.key || ''
  const osLabel = hostOSLabel(host)
  const uptime = formatUptime(metricNumber(host.latest, 'host.uptime_seconds'))
  const network = (state?.network && typeof state.network === 'object'
    ? state.network
    : {}) as NetworkState
  const tailscale = extractTailscale(host)
  const localIP = String(network.local_ipv4 || state?.local_ip || '—')
  const publicIP = String(network.public_ip || state?.public_ip || '—')
  const tsIP = String(tailscale?.ipv4 || network.tailscale_ip || state?.tailscale_ip || '—')
  const tsOnline = !!tailscale?.online
  const tsAvailable = !!tailscale?.available
  const latency = hostLatency(host)
  const latencyLine = latency ? latencyTargetLine(latency) : ''
  const latencyFail = (latency?.fail_count ?? 0) > 0
  const services = hostServices(host)
  const svcBadge = servicesBadge(services)
  const disks = hostDiskHealth(host)
  const diskBadge = diskHealthBadge(disks)
  const expiry = hostExpiry(host)
  const expBadge = expiryBadge(expiry)
  const swap = swapStat(host.latest)
  const load = loadStat(host.latest)
  const ips = hostIPChanges(host)
  const localChanged = ipChangeIsRecent(ips.local)
  const publicChanged = ipChangeIsRecent(ips.public)
  const specs = hardwareRows(host)
  const showGpuUsage = gpuUsage != null || chartGpuUsage.length > 0
  const showCpuTemp = displayTemp != null || chartCpuTemp.length > 0
  const showGpuTemp = gpuTemp != null || chartGpuTemp.length > 0
  const chartCount = 2 + Number(showGpuUsage) + Number(showCpuTemp) + Number(showGpuTemp)

  return (
    <div className="page">
      <header className="page-header">
        <h1>System</h1>
        {hosts.length > 1 && (
          <div className="host-switcher no-swipe">
            {hosts.map((h) => (
              <button
                key={h.id}
                className={h.id === host.id ? 'chip active' : 'chip'}
                onClick={() => onSelectHost(h.id)}
              >
                {h.hostname}
              </button>
            ))}
          </div>
        )}
      </header>

      <div className={`card ${host.stale ? 'stale' : ''}`}>
        <div className="card-title-row">
          <strong>{host.hostname}</strong>
          <span className={`badge ${host.stale ? 'warn' : 'ok'}`}>{host.stale ? 'Stale' : 'Live'} · {timeAgo(host.last_seen_at)}</span>
        </div>
        <div className="stat-row">
          <Metric label="CPU" value={`${fmt(metricNumber(host.latest, 'cpu.usage_percent'))}%`} />
          {(gpuUsage != null || chartGpuUsage.length > 0) && (
            <Metric label="GPU" value={`${fmt(gpuUsage)}%`} />
          )}
          <Metric label="RAM" value={`${fmt(metricNumber(host.latest, 'mem.used_percent'))}%`} />
          <Metric label="Disk" value={`${fmt(metricNumber(host.latest, 'disk.used_percent'))}%`} />
          {swap && <Metric label={swap.label} value={swap.value} warn={swap.warn} />}
          {load && <Metric label={load.label} value={load.value} warn={load.warn} />}
          {(displayTemp != null || chartCpuTemp.length > 0) && (
            <Metric
              label="Temp"
              value={displayTemp == null ? '—' : `${displayTemp.toFixed(0)}°C`}
              warn={displayTemp != null && displayTemp >= 85}
            />
          )}
          {gpuTemp != null && (
            <Metric
              label="GPU °C"
              value={`${gpuTemp.toFixed(0)}°C`}
              warn={gpuTemp >= 90}
            />
          )}
          <Metric label="Uptime" value={uptime} />
          <Metric label="OS" value={osLabel || '—'} />
        </div>
        <div className="muted small" style={{ marginTop: 12 }}>
          {[
            `Mem ${formatBytes(metricNumber(host.latest, 'mem.used_bytes'))} / ${formatBytes(metricNumber(host.latest, 'mem.total_bytes'))}`,
            `Disk ${formatBytes(metricNumber(host.latest, 'disk.used_bytes'))} / ${formatBytes(metricNumber(host.latest, 'disk.total_bytes'))}`,
            swap?.detail ? `Swap ${swap.detail}` : '',
            cpuSource === 'processor_utility' ? 'Windows Processor Utility' : '',
            cpuSource === 'hwinfo' ? 'HWiNFO CPU Utility' : '',
            cpuSensor || '',
            maxTemp != null && cpuTemp != null && maxTemp !== cpuTemp ? `Max ${maxTemp.toFixed(0)}°C` : '',
            gpuLabel ? gpuLabel.replace(/^lhm:|^hwinfo:/, '').split(' /')[0] : '',
          ].filter(Boolean).join(' · ')}
        </div>
      </div>

      {servicesVisible(services) && (
        <div className="card" style={{ marginTop: 12 }}>
          <div className="card-title-row">
            <strong>Services</strong>
            {svcBadge && <span className={`badge ${svcBadge.tone}`}>{svcBadge.label}</span>}
          </div>
          {services.pending_reboot && (
            <p className="error" style={{ marginTop: 10 }}>Windows update needs a reboot</p>
          )}
          {typeof services.pending_updates === 'number' && services.pending_updates > 0 && (
            <p className="warn" style={{ marginTop: 10 }}>
              {services.pending_updates === 1
                ? '1 Windows update waiting'
                : `${services.pending_updates} Windows updates waiting`}
            </p>
          )}
          {(services.units || []).length > 0 && (
            <ul className="plain-list" style={{ marginTop: 10 }}>
              {(services.units || []).map((u) => (
                <li key={`${u.kind}-${u.id}`} className={u.ok ? '' : 'error'}>
                  <strong>{u.name || u.id}</strong>
                  <span className="muted small">
                    {' · '}
                    {u.kind === 'docker' ? 'docker' : 'systemd'}
                    {u.detail ? ` · ${u.detail}` : u.state ? ` · ${u.state}` : ''}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {diskHealthVisible(disks) && (
        <div className="card" style={{ marginTop: 12 }}>
          <div className="card-title-row">
            <strong>Drives</strong>
            {diskBadge && <span className={`badge ${diskBadge.tone}`}>{diskBadge.label}</span>}
          </div>
          <ul className="plain-list" style={{ marginTop: 10 }}>
            {(disks.drives || []).map((d) => (
              <li key={d.name || d.model} className={diskIsFailed(d) ? 'error' : ''}>
                <strong>{d.model || d.name}</strong>
                <span className="muted small">{diskLine(d) ? ` · ${diskLine(d)}` : ''}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {expiryVisible(expiry) && (
        <div className="card" style={{ marginTop: 12 }}>
          <div className="card-title-row">
            <strong>Expiry</strong>
            {expBadge && <span className={`badge ${expBadge.tone}`}>{expBadge.label}</span>}
          </div>
          <ul className="plain-list" style={{ marginTop: 10 }}>
            {expiry.map((item) => (
              <li key={item.id} className={item.expired ? 'error' : item.warning ? 'warn' : ''}>
                <strong>{item.name}</strong>
                <span className="muted small">
                  {' · '}
                  {item.kind === 'tls' ? 'TLS' : 'token'}
                  {item.detail ? ` ${item.detail}` : ''}
                  {expiryLine(item) ? ` · ${expiryLine(item)}` : ''}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <ChartSyncGroup id={`perf-${host.id}`} className={chartGridClass(chartCount)}>
        <SimpleChartCard title="CPU % (7d)" data={chartCpu} color="#5b8cff" domain={[0, 100]} unit="%" />
        {showGpuUsage && (
          <SimpleChartCard title="GPU % (7d)" data={chartGpuUsage} color="#38bdf8" domain={[0, 100]} unit="%" />
        )}
        <SimpleChartCard title="RAM % (7d)" data={chartMem} color="#3ecf8e" domain={[0, 100]} unit="%" />
        {showCpuTemp && (
          <SimpleChartCard title="CPU °C (7d)" data={chartCpuTemp} color="#f0a05a" domain={['auto', 'auto']} unit="°C" />
        )}
        {showGpuTemp && (
          <SimpleChartCard title="GPU °C (7d)" data={chartGpuTemp} color="#c084fc" domain={['auto', 'auto']} unit="°C" />
        )}
      </ChartSyncGroup>

      {specs.length > 0 && (
        <div className="card" style={{ marginTop: 12 }}>
          <div className="card-title-row"><strong>Hardware</strong></div>
          <dl className="status-list">
            {specs.map((row) => (
              <Fragment key={row.label}>
                <dt>{row.label}</dt>
                <dd>{row.value}</dd>
              </Fragment>
            ))}
          </dl>
        </div>
      )}

      <div className="card" style={{ marginTop: 12 }}>
        <div className="card-title-row">
          <strong>Network</strong>
          <span className={`badge ${tsAvailable && tsOnline ? 'ok' : tsAvailable ? 'warn' : 'warn'}`}>
            {tsAvailable ? (tsOnline ? 'Tailscale up' : `Tailscale ${tailscale.backend_state || 'down'}`) : 'No Tailscale'}
          </span>
        </div>
        <div className="stat-row">
          <Metric label="Local" value={localIP} warn={localChanged} />
          <Metric label="Tailscale" value={tsIP} />
          <Metric label="Public" value={publicIP} warn={publicChanged} />
          {latency && (
            <Metric
              label="Latency"
              value={formatLatencyMs(latency.avg_latency_ms)}
              warn={latencyFail}
            />
          )}
        </div>
        <div className="muted small" style={{ marginTop: 12 }}>
          {tailscale?.dns_name || tailscale?.hostname || '—'}
          {tailscale?.exit_node ? ' · exit node' : ''}
          {network.local_ipv6 ? ` · local v6 ${network.local_ipv6}` : ''}
        </div>
        {(
          [
            { line: ipChangeLine('Local', ips.local), warn: localChanged },
            { line: ipChangeLine('Public', ips.public), warn: publicChanged },
          ] as const
        )
          .filter((row) => row.line)
          .map((row) => (
            <div key={row.line} className={`small ${row.warn ? 'warn' : 'muted'}`} style={{ marginTop: 8 }}>
              {row.line}
            </div>
          ))}
        {latencyLine && (
          <div className="muted small" style={{ marginTop: 8 }}>{latencyLine}</div>
        )}
        {(tailscale?.health || []).length > 0 && (
          <ul className="plain-list" style={{ marginTop: 8 }}>
            {(tailscale?.health || []).slice(0, 4).map((h, i) => (
              <li key={`${h}-${i}`} className="error">{h}</li>
            ))}
          </ul>
        )}
        {tailscale?.error && !tsAvailable && (
          <p className="muted small" style={{ marginTop: 8 }}>{tailscale.error}</p>
        )}
      </div>

      {speedtestEnabled(host) && <SpeedtestSection host={host} />}
    </div>
  )
}

function Metric({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className={`stat-value ${warn ? 'error' : ''}`}>{value}</div>
    </div>
  )
}

async function loadOptionalHistory(hostId: string, metric: string, hours = HISTORY_7D): Promise<HistorySample[]> {
  try {
    const res = await client.history(hostId, metric, hours)
    return res.samples || []
  } catch {
    return []
  }
}

async function loadTempHistory(hostId: string, metric: string): Promise<HistorySample[]> {
  try {
    const res = await client.history(hostId, metric, HISTORY_7D)
    if (res.samples.length) return res.samples
  } catch {
    /* metric may not exist on this host */
  }
  if (metric === 'temp.cpu_celsius') {
    try {
      const fallback = await client.history(hostId, 'temp.max_celsius', HISTORY_7D)
      return fallback.samples
    } catch {
      return []
    }
  }
  return []
}

function fmt(n: number | null) {
  return n == null ? '—' : n.toFixed(0)
}
