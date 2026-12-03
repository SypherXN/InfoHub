import type { HostSummary, ModuleDataView } from '../api'
import type { ModulePageProps } from './registry'
import { formatUptime, timeAgo } from '../format'

type PluginItem = {
  name?: string
  version?: string
  status?: string
  kind?: string
  category?: string
  description?: string
  source?: string
  tier?: string
  pinned?: boolean
  revision?: string
}

type SkillItem = { name?: string; category?: string; description?: string }

type CronJob = {
  id?: string
  name?: string
  schedule?: string
  enabled?: boolean
  state?: string
  deliver?: string
  next_run_at?: string | null
  last_run_at?: string | null
  last_status?: string | null
  failure_streak?: number
}

type BotPlatform = {
  name?: string
  state?: string
}

type BotItem = {
  id?: string
  name?: string
  status?: 'running' | 'stopped' | 'unknown' | string
  transport?: 'shared' | 'standalone' | string
  platforms?: BotPlatform[]
}

type HermesData = {
  bots?: BotItem[]
  hermes?: {
    home?: string
    found?: boolean
    version?: string
    release_date?: string
    channel?: string
    revision?: string
    install_method?: string
    python?: string
    openai_sdk?: string
    update?: string
    cli?: boolean
    config_found?: boolean
  }
  gateway?: {
    running?: boolean
    state?: string
    pid?: number | null
    started_at?: string | null
    uptime_seconds?: number | null
    active_agents?: number
    connections?: number
    exit_reason?: string | null
    restart_requested?: boolean
  }
  webapp?: {
    enabled?: boolean
    host?: string | null
    port?: number | null
    public_url?: string
    reachable?: boolean
    overall?: string | null
    auth_required?: boolean
    auth_providers?: string[]
    error_count?: number
    components?: { name: string; status?: string | null; state?: string | null }[]
    platforms?: { configured?: number; connected?: number }
  }
  plugins?: {
    total?: number
    enabled?: number
    disabled_count?: number
    disabled?: string[]
    community?: string[]
    cli_ok?: boolean
    cli_error?: string
    by_category?: { category: string; total: number; enabled: number }[]
    items?: PluginItem[]
  }
  skills?: {
    total?: number
    by_category?: { category: string; count: number }[]
    items?: SkillItem[]
  }
  cron?: {
    total?: number
    enabled?: number
    failed?: string[]
    updated_at?: string | null
    items?: CronJob[]
  }
  mcp_servers?: { name: string; url?: string; enabled?: boolean; auth?: string }[]
  platforms?: { name: string; enabled?: boolean; port?: number | null }[]
  model?: { default?: string | null; provider?: string | null }
  notes?: string[]
}

export default function HermesPage({ hosts, moduleId = 'hermes' }: ModulePageProps) {
  const views = hosts
    .map((host) => ({ host, view: host.module_data?.[moduleId] }))
    .filter((row) => row.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>Hermes Agent</h1>
        <p className="muted">Gateway, bots, webapp, plugins, skills and schedules on the host running Hermes</p>
      </header>

      {views.length === 0 && (
        <div className="card empty">
          Hermes is not reporting yet. Install the hermes module on the host and enable it in Settings.
        </div>
      )}

      {views.map(({ host, view }) => (
        <HermesCards key={host.id} host={host} view={view!} />
      ))}
    </div>
  )
}

function HermesCards({ host, view }: { host: HostSummary; view: ModuleDataView }) {
  const data = (view.data || {}) as HermesData
  const hermes = data.hermes || {}
  const gateway = data.gateway || {}
  const webapp = data.webapp || {}
  const plugins = data.plugins || {}
  const skills = data.skills || {}
  const cron = data.cron || {}
  const tone = view.quality === 'ok' && !view.stale ? 'ok' : view.quality === 'error' ? 'error' : 'warn'

  const pluginItems = Array.isArray(plugins.items) ? plugins.items : []
  const skillItems = Array.isArray(skills.items) ? skills.items : []
  const jobs = Array.isArray(cron.items) ? cron.items : []
  const failed = Array.isArray(cron.failed) ? cron.failed : []
  const notes = Array.isArray(data.notes) ? data.notes : []

  return (
    <>
      <div className={`card ${view.stale ? 'stale' : ''}`}>
        <div className="card-title-row">
          <strong>{host.hostname}</strong>
          <span className={`badge ${tone}`}>
            {view.quality || 'unknown'} · {timeAgo(view.observed_at || '')}
          </span>
        </div>

        <div className="card-title-row" style={{ marginTop: 12, marginBottom: 0 }}>
          <div style={{ minWidth: 0 }}>
            <div className="big" style={{ fontSize: '1.5rem', lineHeight: 1.2 }}>
              Hermes {hermes.version || 'version unknown'}
            </div>
            <div className="muted small">
              {[
                hermes.channel,
                hermes.release_date ? `released ${hermes.release_date}` : '',
                hermes.revision ? `rev ${hermes.revision}` : '',
                hermes.install_method ? `${hermes.install_method} install` : '',
              ]
                .filter(Boolean)
                .join(' · ') || hermes.home || 'home not configured'}
            </div>
          </div>
          <span className={`badge ${hermes.update === 'Up to date' ? 'ok' : 'warn'}`} style={{ whiteSpace: 'nowrap' }}>
            {hermes.update || 'update unknown'}
          </span>
        </div>

        <div className="stat-row" style={{ marginTop: 16 }}>
          <Stat
            label="Gateway"
            value={gateway.running ? 'Running' : 'Down'}
            ok={gateway.running === true}
          />
          <Stat label="Uptime" value={formatUptime(numberOrNull(gateway.uptime_seconds))} />
          <Stat label="Active agents" value={countText(numberOrNull(gateway.active_agents))} />
          <Stat
            label="Webapp"
            value={webapp.reachable ? webapp.overall || 'Reachable' : 'Unreachable'}
            ok={webapp.reachable === true && (webapp.overall || 'ok') === 'ok'}
          />
          <Stat label="Platforms" value={platformText(webapp)} />
          <Stat label="Python" value={hermes.python || '—'} />
        </div>

        {webapp.public_url && (
          <div className="muted small" style={{ marginTop: 10 }}>
            {webapp.host || '127.0.0.1'}:{webapp.port ?? '—'} · {webapp.public_url}
            {webapp.auth_required ? ` · auth ${(webapp.auth_providers || []).join(', ') || 'required'}` : ''}
          </div>
        )}
        {view.error && <p className="error" style={{ marginTop: 8 }}>{view.error}</p>}
        {notes.map((note) => (
          <p key={note} className="muted small" style={{ marginTop: 6, marginBottom: 0 }}>
            {note}
          </p>
        ))}
      </div>

      <BotsCard bots={data.bots} stale={Boolean(view.stale)} observedAt={view.observed_at} />

      <div className="card-grid" style={{ marginTop: 12 }}>
        <div className="card" style={{ margin: 0 }}>
          <div className="card-title-row">
            <strong>Plugins</strong>
            <span className="muted small">{plugins.cli_ok === false ? 'manifest only' : 'live'}</span>
          </div>
          <div className="stat-row" style={{ marginTop: 0 }}>
            <Stat label="Installed" value={countText(numberOrNull(plugins.total))} />
            <Stat label="Enabled" value={countText(numberOrNull(plugins.enabled))} ok={true} />
            <Stat label="Community" value={countText((plugins.community || []).length)} />
          </div>
          <div className="amp-player-list" style={{ marginTop: 10 }}>
            {(plugins.by_category || []).map((group) => (
              <span key={group.category} className="amp-player-chip">
                {group.category} {group.enabled}/{group.total}
              </span>
            ))}
          </div>
          {(plugins.disabled || []).length > 0 && (
            <p className="muted small" style={{ marginTop: 10, marginBottom: 0 }}>
              Off: {(plugins.disabled || []).join(', ')}
            </p>
          )}
        </div>

        <div className="card" style={{ margin: 0 }}>
          <div className="card-title-row">
            <strong>Skills</strong>
            <span className="muted small">{countText(numberOrNull(skills.total))} installed</span>
          </div>
          <div className="amp-player-list" style={{ marginTop: 0 }}>
            {(skills.by_category || []).map((group) => (
              <span key={group.category} className="amp-player-chip">
                {group.category} {group.count}
              </span>
            ))}
          </div>
        </div>

        <div className="card" style={{ margin: 0 }}>
          <div className="card-title-row">
            <strong>Cron</strong>
            <span className={`badge ${failed.length > 0 ? 'error' : 'ok'}`}>
              {failed.length > 0 ? `${failed.length} failing` : 'Healthy'}
            </span>
          </div>
          <div className="stat-row" style={{ marginTop: 0 }}>
            <Stat label="Jobs" value={countText(numberOrNull(cron.total))} />
            <Stat label="Enabled" value={countText(numberOrNull(cron.enabled))} />
          </div>
          {jobs.length > 0 ? (
            <ul className="list" style={{ margin: '10px 0 0', padding: 0, listStyle: 'none' }}>
              {jobs.map((job) => (
                <li key={job.id || job.name} style={{ padding: '4px 0' }}>
                  <div className="card-title-row" style={{ margin: 0 }}>
                    <strong>{job.name || job.id}</strong>
                    <span className={`badge ${cronTone(job)}`}>{cronLabel(job)}</span>
                  </div>
                  <div className="muted small">
                    {job.schedule || 'no schedule'}
                    {nextRun(job.next_run_at)}
                    {job.last_status ? ` · last ${job.last_status}` : ''}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted small" style={{ marginTop: 10, marginBottom: 0 }}>No cron jobs</p>
          )}
        </div>
      </div>
      <IntegrationsCard data={data} />

      <section className="card" aria-label="Plugins" style={{ marginTop: 12 }}>
        <h2 className="card-title-row" style={{ marginTop: 0, fontSize: 'inherit' }}>
          Plugin inventory
          <span className="muted small">{pluginItems.length} entries</span>
        </h2>
        {pluginItems.length > 0 ? (
          <details>
            <summary className="muted small" style={{ cursor: 'pointer' }}>
              Show all {pluginItems.length} plugins
            </summary>
            <div style={{ marginTop: 10, overflowX: 'auto' }}>
              <table className="hermes-table small">
                <thead>
                  <tr>
                    <th>Plugin</th>
                    <th>Category</th>
                    <th>Kind</th>
                    <th>Status</th>
                    <th>Version</th>
                  </tr>
                </thead>
                <tbody>
                  {pluginItems.map((item, i) => (
                    <tr key={`${item.name}:${item.version}:${i}`}>
                      <td>
                        <div>{item.name}</div>
                        {item.tier === 'community' && (
                          <span className="muted small">community{item.revision ? ` · ${item.revision}` : ''}</span>
                        )}
                      </td>
                      <td className="muted small">{item.category || '—'}</td>
                      <td className="muted small">{item.kind || '—'}</td>
                      <td>
                        <span className={`badge ${pluginTone(item.status)}`}>{item.status || 'unknown'}</span>
                      </td>
                      <td className="muted small">{item.version || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        ) : (
          <p className="muted" style={{ marginBottom: 0 }}>Plugin list not reported</p>
        )}
      </section>

      <section className="card" aria-label="Skills" style={{ marginTop: 12 }}>
        <h2 className="card-title-row" style={{ marginTop: 0, fontSize: 'inherit' }}>
          Installed skills
          <span className="muted small">{skillItems.length}</span>
        </h2>
        {skillItems.length > 0 ? (
          <details>
            <summary className="muted small" style={{ cursor: 'pointer' }}>
              Show all {skillItems.length} skills
            </summary>
            <ul className="list" style={{ margin: '10px 0 0', padding: 0, listStyle: 'none' }}>
              {skillItems.map((skill, i) => (
                <li key={`${skill.name}:${i}`} style={{ padding: '4px 0' }}>
                  <strong>{skill.name}</strong>{' '}
                  <span className="muted small">{skill.category}</span>
                  {skill.description && <div className="muted small">{skill.description}</div>}
                </li>
              ))}
            </ul>
          </details>
        ) : (
          <p className="muted" style={{ marginBottom: 0 }}>No skills reported</p>
        )}
      </section>
    </>
  )
}

function BotsCard({
  bots,
  stale,
  observedAt,
}: {
  bots?: BotItem[]
  stale: boolean
  observedAt?: string
}) {
  if (!Array.isArray(bots)) return null

  const runningCount = bots.filter(
    (bot) => typeof bot?.status === 'string' && bot.status.trim().toLowerCase() === 'running',
  ).length

  return (
    <section className={`card ${stale ? 'stale' : ''}`} aria-label="Bots" style={{ marginTop: 12 }}>
      <h2 className="card-title-row" style={{ marginTop: 0, fontSize: 'inherit' }}>
        Bots
        {stale ? (
          <span className="badge warn">
            {observedAt ? `Stale · ${timeAgo(observedAt)}` : 'Stale'}
          </span>
        ) : (
          <span className="muted small">
            {bots.length > 0 ? `${runningCount}/${bots.length} running` : '0 detected'}
          </span>
        )}
      </h2>

      {stale && bots.length > 0 && (
        <p className="muted small" style={{ margin: '0 0 8px' }}>
          Last reported state — data is stale and may not reflect current status.
        </p>
      )}

      {bots.length > 0 ? (
        <ul className="list" style={{ margin: 0, padding: 0, listStyle: 'none' }}>
          {bots.map((bot, idx) => {
            const label =
              (typeof bot?.name === 'string' && bot.name) ||
              (typeof bot?.id === 'string' && bot.id) ||
              'Unnamed bot'
            const transport = botTransportLabel(bot?.transport)
            const platforms = Array.isArray(bot?.platforms) ? bot.platforms : []
            const hasMeta = Boolean(transport) || platforms.length > 0
            return (
              <li
                key={(typeof bot?.id === 'string' && bot.id) || (typeof bot?.name === 'string' && bot.name) || idx}
                style={{
                  padding: '6px 0',
                  borderTop: idx > 0 ? '1px solid rgba(255,255,255,0.06)' : undefined,
                }}
              >
                <div className="card-title-row" style={{ margin: 0 }}>
                  <strong style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{label}</strong>
                  <span
                    className={`badge ${botStatusTone(bot?.status, stale)}`}
                    style={{ whiteSpace: 'nowrap' }}
                  >
                    {botStatusLabel(bot?.status, stale)}
                  </span>
                </div>
                {hasMeta && (
                  <div
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      alignItems: 'center',
                      gap: 6,
                      marginTop: 4,
                    }}
                  >
                    {transport && <span className="muted small">{transport}</span>}
                    {platforms.map((platform, pIdx) => {
                      const pName =
                        typeof platform?.name === 'string' && platform.name ? platform.name : 'connector'
                      const pState =
                        typeof platform?.state === 'string' && platform.state ? platform.state : 'unknown'
                      return (
                        <span
                          key={`${pName}:${pIdx}`}
                          className={`badge ${connectorTone(platform?.state, stale)}`}
                        >
                          {pName}: {pState}
                        </span>
                      )
                    })}
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      ) : (
        <p className="muted small" style={{ margin: 0 }}>
          No bots reported
        </p>
      )}
    </section>
  )
}

function botStatusTone(status?: unknown, stale?: boolean): string {
  if (stale) return 'warn'
  const normalized = typeof status === 'string' ? status.trim().toLowerCase() : ''
  if (normalized === 'running') return 'ok'
  if (normalized === 'stopped') return 'error'
  return 'warn'
}

function botStatusLabel(status?: unknown, stale?: boolean): string {
  const raw = typeof status === 'string' ? status.trim() : ''
  const normalized = raw.toLowerCase()
  const base =
    normalized === 'running'
      ? 'running'
      : normalized === 'stopped'
        ? 'stopped'
        : normalized === 'unknown' || !normalized
          ? 'unknown'
          : raw
  if (stale) return `Last seen ${base}`
  return base.charAt(0).toUpperCase() + base.slice(1)
}

function botTransportLabel(transport?: unknown): string {
  if (typeof transport !== 'string') return ''
  const trimmed = transport.trim()
  const normalized = trimmed.toLowerCase()
  if (normalized === 'shared') return 'Shared gateway'
  if (normalized === 'standalone') return 'Standalone'
  return trimmed
}

function connectorTone(state?: unknown, stale?: boolean): string {
  if (stale) return ''
  const normalized = typeof state === 'string' ? state.trim().toLowerCase() : ''
  if (['connected', 'ok', 'ready', 'up', 'running', 'online'].includes(normalized)) return 'ok'
  if (['error', 'failed', 'down', 'disconnected', 'offline'].includes(normalized)) return 'error'
  return 'warn'
}

function IntegrationsCard({ data }: { data: HermesData }) {
  const mcp = Array.isArray(data.mcp_servers) ? data.mcp_servers : []
  const platforms = Array.isArray(data.platforms) ? data.platforms : []
  const model = data.model || {}
  return (
    <section className="card" aria-label="Integrations" style={{ marginTop: 12 }}>
      <h2 className="card-title-row" style={{ marginTop: 0, fontSize: 'inherit' }}>
        Integrations
        <span className="muted small">
          {mcp.length} MCP · {platforms.length} platform{platforms.length === 1 ? '' : 's'}
        </span>
      </h2>
      {model.default && (
        <div className="muted small" style={{ marginBottom: 8 }}>
          Model {model.default}
          {model.provider ? ` via ${model.provider}` : ''}
        </div>
      )}
      <ul className="list" style={{ margin: 0, padding: 0, listStyle: 'none' }}>
        {mcp.map((server) => (
          <li key={`mcp:${server.name}`} style={{ padding: '4px 0' }}>
            <div className="card-title-row" style={{ margin: 0 }}>
              <strong>MCP · {server.name}</strong>
              <span className={`badge ${server.enabled ? 'ok' : 'warn'}`}>{server.enabled ? 'on' : 'off'}</span>
            </div>
            <div className="muted small">
              {server.url || 'no url'}
              {server.auth ? ` · ${server.auth}` : ''}
            </div>
          </li>
        ))}
        {platforms.map((platform) => (
          <li key={`platform:${platform.name}`} style={{ padding: '4px 0' }}>
            <div className="card-title-row" style={{ margin: 0 }}>
              <strong>Platform · {platform.name}</strong>
              <span className={`badge ${platform.enabled ? 'ok' : 'warn'}`}>{platform.enabled ? 'on' : 'off'}</span>
            </div>
            {platform.port != null && <div className="muted small">port {platform.port}</div>}
          </li>
        ))}
      </ul>
    </section>
  )
}

function Stat({ label, value, ok }: { label: string; value: string; ok?: boolean }) {
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className={`stat-value ${ok === false ? 'error' : ''}`}>{value}</div>
    </div>
  )
}

function numberOrNull(value: unknown): number | null {
  return typeof value === 'number' && !Number.isNaN(value) ? value : null
}

function countText(value: number | null): string {
  return value == null ? '—' : String(value)
}

function platformText(webapp: HermesData['webapp']): string {
  const platforms = webapp?.platforms
  if (!platforms) return '—'
  return `${platforms.connected ?? 0}/${platforms.configured ?? 0}`
}

function pluginTone(status?: string): string {
  if (status === 'enabled') return 'ok'
  if (status === 'not enabled') return 'warn'
  return 'warn'
}

function cronTone(job: CronJob): string {
  if (!job.enabled) return 'muted'
  if ((job.failure_streak || 0) > 0 || job.last_status === 'failed' || job.last_status === 'error') return 'error'
  return 'ok'
}

function cronLabel(job: CronJob): string {
  if (!job.enabled) return 'off'
  if ((job.failure_streak || 0) > 0) return 'failing'
  return job.state || 'scheduled'
}

/** Schedule times are in the future: timeAgo() clamps negatives to "0s ago". */
function nextRun(iso?: string | null): string {
  if (!iso) return ''
  const t = new Date(iso).getTime()
  if (Number.isNaN(t)) return ''
  const min = Math.round((t - Date.now()) / 60000)
  if (min <= 0) return ' · due'
  if (min < 60) return ` · next in ${min}m`
  const hours = Math.floor(min / 60)
  if (hours < 48) return min % 60 ? ` · next in ${hours}h ${min % 60}m` : ` · next in ${hours}h`
  return ` · next in ${Math.floor(hours / 24)}d`
}

