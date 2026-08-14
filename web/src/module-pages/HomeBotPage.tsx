import type { ModulePageProps } from './registry'
import { timeAgo, formatBytes } from '../format'
import { backupPhrase, type BackupInfo } from '../backup'

type HomeBotData = {
  source?: string
  fetched_at?: string
  settings?: { timezone?: string }
  attention?: string[]
  health?: { status?: string }
  calendar_today?: { total_count?: number; titles?: string[]; items?: Array<{ title?: string; start?: string; type?: string }> }
  calendar_upcoming?: { total_count?: number; titles?: string[]; items?: Array<{ title?: string; start?: string }> }
  tasks_open?: { count?: number; titles?: string[] }
  buy_active?: { count?: number; items?: Array<{ name?: string; store?: string; age_days?: number | null }> }
  buy_stale?: { days?: number; count?: number; titles?: string[] }
  buy_recurring_due?: { count?: number; titles?: string[] }
  wishlist?: { active_count?: number; titles?: string[] }
  meals?: { count?: number; titles?: string[]; dinner?: string | null; week_ahead_count?: number }
  money?: { open_balance_count?: number; highlights?: Array<{ label?: string; balance?: number }> }
  budget?: {
    month?: string
    income?: number
    expenses?: number
    net?: number
    top_categories?: Array<{ label?: string; total?: number }>
    envelope_warnings?: Array<{ label?: string; pct?: number }>
    bills_due_soon?: Array<{ name?: string; due_day?: number; estimate?: number }>
    goals?: Array<{ name?: string; current?: number; target?: number }>
  }
  budget_alerts?: { pending_count?: number }
  google_calendar?: { connected?: boolean; last_sync_at?: string | null; last_error?: string | null }
  ops?: { database_bytes?: number; table_counts?: Record<string, number | undefined> }
  backup?: BackupInfo
}

export default function HomeBotPage({ hosts, moduleId = 'homebot' }: ModulePageProps) {
  const views = hosts
    .map((h) => ({ host: h, view: h.module_data?.[moduleId] }))
    .filter((x) => x.view)

  return (
    <div className="page">
      <header className="page-header">
        <h1>HomeBot</h1>
        <p className="muted">Household snapshot from local HomeBot SQLite</p>
      </header>

      {views.length === 0 && (
        <div className="card empty">
          HomeBot module not reporting yet. Point <code>database_path</code> / <code>HOMEBOT_DATABASE_PATH</code> at
          <code> homebot.db</code> and enable the module.
        </div>
      )}

      {views.map(({ host, view }) => {
        const data = (view?.data || {}) as HomeBotData
        const tone = view?.quality === 'ok' && !view.stale ? 'ok' : 'warn'
        const budget = data.budget
        const backup = backupPhrase(data.backup)

        return (
          <div key={host.id} className={`card ${view?.stale ? 'stale' : ''}`}>
            <div className="card-title-row">
              <strong>{host.hostname}</strong>
              <span className={`badge ${tone}`}>
                {view?.quality || 'unknown'} · {timeAgo(view?.observed_at || '')}
              </span>
            </div>
            <div className="muted small">
              {data.settings?.timezone || 'UTC'}
              {data.ops?.database_bytes != null ? ` · DB ${formatBytes(data.ops.database_bytes)}` : ''}
              {data.google_calendar?.connected ? ' · Google on' : ' · Google off'}
            </div>

            {(data.attention || []).length > 0 && (
              <div className="card" style={{ marginTop: 12, marginBottom: 0 }}>
                <div className="card-title-row"><strong>Needs attention</strong></div>
                <ul className="plain-list">
                  {(data.attention || []).map((a, i) => (
                    <li key={`${a}-${i}`} className="error">{a}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="stat-row" style={{ marginTop: 16 }}>
              <Stat label="Today" value={String(data.calendar_today?.total_count ?? '—')} />
              <Stat label="Buy" value={String(data.buy_active?.count ?? '—')} />
              <Stat label="Stale buy" value={String(data.buy_stale?.count ?? '—')} ok={(data.buy_stale?.count ?? 0) === 0} />
              <Stat label="Budget alerts" value={String(data.budget_alerts?.pending_count ?? '—')} ok={(data.budget_alerts?.pending_count ?? 0) === 0} />
              <Stat label="Backup" value={backup?.short ?? '—'} ok={backup?.ok !== false} />
            </div>

            <div className="summary-strip" style={{ marginTop: 16 }}>
              <div>
                <div className="muted small">Dinner</div>
                <div className="big">{data.meals?.dinner || '—'}</div>
              </div>
              <div>
                <div className="muted small">{budget?.month || 'Month'} net</div>
                <div className="big">{fmtMoney(budget?.net)}</div>
              </div>
              <div>
                <div className="muted small">Wishlist</div>
                <div className="big">{data.wishlist?.active_count ?? '—'}</div>
              </div>
              <div>
                <div className="muted small">Open tasks</div>
                <div className="big">{data.tasks_open?.count ?? '—'}</div>
              </div>
            </div>

            <div className="chart-grid" style={{ marginTop: 16 }}>
              <ListCard
                title="Today"
                items={(data.calendar_today?.items || []).map((i) => i.title || '').filter(Boolean)}
                empty="No events today"
              />
              <ListCard title="Meals" items={data.meals?.titles} empty="No meals planned" />
              <ListCard
                title="Buy list"
                items={(data.buy_active?.items || []).map((i) =>
                  [i.name, i.store].filter(Boolean).join(' · '),
                )}
                empty="Buy list empty"
              />
              <ListCard title="Wishlist" items={data.wishlist?.titles} empty="No wishlist items" />
              <ListCard title="Tasks" items={data.tasks_open?.titles} empty="No open tasks" />
              <ListCard title="Upcoming" items={data.calendar_upcoming?.titles} empty="Nothing upcoming" />
            </div>

            {budget && (
              <div className="chart-grid" style={{ marginTop: 16 }}>
                <div className="card" style={{ margin: 0 }}>
                  <div className="card-title-row"><strong>Budget</strong></div>
                  <div className="muted small">
                    Income {fmtMoney(budget.income)} · Expenses {fmtMoney(budget.expenses)}
                  </div>
                  <ul className="plain-list" style={{ marginTop: 8 }}>
                    {(budget.top_categories || []).length === 0 && <li className="muted">No category spend</li>}
                    {(budget.top_categories || []).map((c) => (
                      <li key={c.label}>{c.label}: {fmtMoney(c.total)}</li>
                    ))}
                  </ul>
                </div>
                <ListCard
                  title="Envelope warnings"
                  items={(budget.envelope_warnings || []).map((e) => `${e.label} ${e.pct}%`)}
                  empty="Envelopes OK"
                />
                <ListCard
                  title="Bills due soon"
                  items={(budget.bills_due_soon || []).map((b) => `${b.name} (day ${b.due_day})`)}
                  empty="No bills soon"
                />
                <ListCard
                  title="Goals"
                  items={(budget.goals || []).map((g) => `${g.name}: ${fmtMoney(g.current)} / ${fmtMoney(g.target)}`)}
                  empty="No goals"
                />
              </div>
            )}

            {(data.money?.highlights || []).length > 0 && (
              <div className="card" style={{ marginTop: 16 }}>
                <div className="card-title-row"><strong>Money balances</strong></div>
                <ul className="plain-list">
                  {(data.money?.highlights || []).map((h, i) => (
                    <li key={`${h.label}-${i}`}>{h.label}: {fmtMoney(h.balance)}</li>
                  ))}
                </ul>
              </div>
            )}

            {data.google_calendar?.last_error && (
              <p className="error" style={{ marginTop: 12 }}>{data.google_calendar.last_error}</p>
            )}
            {view?.error && <p className="error" style={{ marginTop: 12 }}>{view.error}</p>}
          </div>
        )
      })}
    </div>
  )
}

function ListCard({ title, items, empty }: { title: string; items?: string[]; empty: string }) {
  return (
    <div className="card" style={{ margin: 0 }}>
      <div className="card-title-row"><strong>{title}</strong></div>
      <ul className="plain-list">
        {(items || []).length === 0 && <li className="muted">{empty}</li>}
        {(items || []).map((t, i) => (
          <li key={`${t}-${i}`}>{t}</li>
        ))}
      </ul>
    </div>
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

function fmtMoney(n?: number | null): string {
  if (n == null || Number.isNaN(n)) return '—'
  return n.toLocaleString(undefined, { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })
}
