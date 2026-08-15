import { useEffect, useState } from 'react'
import { client, clearAuth, getRole, getToken, setAuth, type ModuleConfigEntry } from '../api'
import type { ModulePageProps } from './registry'
import {
  getTabletDisplayMode,
  getTapWakeIdleSeconds,
  setTabletDisplayMode,
  setTapWakeIdleSeconds,
  type TabletDisplayMode,
} from '../tabletDisplay'
import { AdminPairingCard } from '../KioskPairing'
import { backupPhrase } from '../backup'

export default function SettingsPage({ hosts, adminMode, dashboard }: ModulePageProps) {
  const [tokenInput, setTokenInput] = useState(getToken())
  const [roleInput, setRoleInput] = useState(getRole() || 'kiosk')
  const [message, setMessage] = useState('')
  const [createdToken, setCreatedToken] = useState('')
  const [enrollInput, setEnrollInput] = useState('')
  const [selectedHost, setSelectedHost] = useState(hosts[0]?.id || '')
  const [modules, setModules] = useState<ModuleConfigEntry[]>([])
  const [installed, setInstalled] = useState<Array<{ id: string; name: string; version: string }>>([])
  const [displayMode, setDisplayMode] = useState<TabletDisplayMode>(getTabletDisplayMode())
  const [idleMinutes, setIdleMinutes] = useState(Math.round(getTapWakeIdleSeconds() / 60))
  const [sitePath, setSitePath] = useState('')
  const [siteResolved, setSiteResolved] = useState('')
  const [siteJSON, setSiteJSON] = useState('')
  const [siteExists, setSiteExists] = useState(false)
  const dbBackup = backupPhrase(dashboard?.backup)
  const keepDays = dashboard?.backup?.keep_days ?? 7

  useEffect(() => {
    if (!adminMode) return
    client.getSiteConfig().then((view) => {
      setSitePath(view.configured_path)
      setSiteResolved(view.path)
      setSiteExists(view.exists)
      setSiteJSON(JSON.stringify(view.config ?? {}, null, 2))
      if (view.error) setMessage(view.error)
    }).catch((e) => setMessage(String(e)))
  }, [adminMode])

  useEffect(() => {
    if (!adminMode || !selectedHost) return
    client.getHostModules(selectedHost).then((cfg) => {
      setModules(cfg.modules ?? [])
      setInstalled(cfg.installed ?? [])
    }).catch((e) => setMessage(String(e)))
  }, [adminMode, selectedHost])

  useEffect(() => {
    if (!selectedHost && hosts[0]) setSelectedHost(hosts[0].id)
  }, [hosts, selectedHost])

  return (
    <div className="page">
      <header className="page-header">
        <h1>Settings</h1>
        <p className="muted">Kiosk is read-mostly. Module toggles require an admin token.</p>
      </header>

      <div className="card no-swipe">
        <strong>Tablet display</strong>
        <p className="muted small">
          Default is in-app tap-to-wake (screen blacks out after idle). Optionally use Fully Kiosk Browser for
          boot-on-start, locked kiosk, or camera motion wake.
        </p>
        <label className="field">
          <span>Display mode</span>
          <select
            value={displayMode}
            onChange={(e) => {
              const mode = e.target.value as TabletDisplayMode
              setDisplayMode(mode)
              setTabletDisplayMode(mode)
              setMessage(
                mode === 'tap-wake'
                  ? 'Tap-to-wake enabled'
                  : 'Fully Kiosk mode selected — in-app screensaver off',
              )
            }}
          >
            <option value="tap-wake">Tap to wake (default)</option>
            <option value="fully-kiosk">Fully Kiosk Browser (external)</option>
          </select>
        </label>
        {displayMode === 'tap-wake' ? (
          <>
            <label className="field">
              <span>Idle before blackout (minutes)</span>
              <input
                type="number"
                min={1}
                max={60}
                value={idleMinutes}
                onChange={(e) => setIdleMinutes(Number(e.target.value) || 5)}
              />
            </label>
            <button
              className="btn primary"
              onClick={() => {
                setTapWakeIdleSeconds(idleMinutes * 60)
                setTabletDisplayMode('tap-wake')
                setMessage(`Tap-to-wake after ${idleMinutes} min idle`)
              }}
            >
              Save tap-to-wake
            </button>
            <p className="muted small" style={{ marginTop: 12 }}>
              Also set Android screen timeout generously (or keep awake while charging) so the PWA can show its own
              blackout instead of the OS locking first. Use charging protection while wall-mounted.
            </p>
          </>
        ) : (
          <div className="muted small" style={{ marginTop: 12 }}>
            <p>Fully Kiosk setup tips:</p>
            <ul className="plain-list">
              <li>Set start URL to your InfoHub API / PWA address</li>
              <li>Enable start on boot + kiosk mode / pin as launcher</li>
              <li>Optional: motion detection for proximity wake</li>
              <li>Keep this mode selected so InfoHub does not add a second screensaver</li>
              <li>Keep Wi‑Fi unrestricted + charging protection on</li>
            </ul>
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-title-row">
          <strong>InfoHub database</strong>
          <span className={`badge ${dbBackup?.ok ? 'ok' : 'warn'}`}>{dbBackup?.short || 'None'}</span>
        </div>
        <p className="muted small" style={{ marginTop: 10 }}>
          {dbBackup?.text || 'No backup yet'} · keeping {keepDays} days
        </p>
      </div>

      {adminMode && (
        <div className="card no-swipe">
          <div className="card-title-row">
            <strong>Home & work</strong>
            <span className={`badge ${siteExists ? 'ok' : 'warn'}`}>{siteExists ? 'On disk' : 'Not created'}</span>
          </div>
          <p className="muted small" style={{ marginTop: 10 }}>
            Coordinates and labels live in a JSON file on the API host. The database only stores the file path
            (default <code>site.json</code> next to <code>infohub.db</code>). Agents receive weather/commute
            settings from this file; the kiosk dashboard does not.
          </p>
          <label className="field">
            <span>Configured path (blank = default)</span>
            <input value={sitePath} onChange={(e) => setSitePath(e.target.value)} placeholder={siteResolved || 'site.json'} />
          </label>
          {siteResolved && (
            <p className="muted small" style={{ marginTop: 8 }}>
              Resolves to <code>{siteResolved}</code>
            </p>
          )}
          <label className="field">
            <span>site.json</span>
            <textarea
              value={siteJSON}
              onChange={(e) => setSiteJSON(e.target.value)}
              spellCheck={false}
              rows={16}
            />
          </label>
          <button
            className="btn primary"
            onClick={async () => {
              try {
                const config = JSON.parse(siteJSON) as Record<string, unknown>
                const view = await client.updateSiteConfig({ path: sitePath, config })
                setSitePath(view.configured_path)
                setSiteResolved(view.path)
                setSiteExists(view.exists)
                setSiteJSON(JSON.stringify(view.config ?? {}, null, 2))
                setMessage(view.exists ? 'Saved site.json' : 'Saved path')
              } catch (e) {
                setMessage(String(e))
              }
            }}
          >
            Save site.json
          </button>
        </div>
      )}

      <div className="card no-swipe">
        <strong>Device credentials</strong>
        <label className="field">
          <span>API token</span>
          <input value={tokenInput} onChange={(e) => setTokenInput(e.target.value)} placeholder="kiosk_… or admin token" />
        </label>
        <label className="field">
          <span>Role label</span>
          <select value={roleInput} onChange={(e) => setRoleInput(e.target.value)}>
            <option value="kiosk">kiosk</option>
            <option value="admin">admin</option>
          </select>
        </label>
        <div className="btn-row">
          <button
            className="btn primary"
            onClick={() => {
              setAuth(tokenInput.trim(), roleInput)
              setMessage('Saved. Reloading dashboard…')
              window.location.reload()
            }}
          >
            Save
          </button>
          <button
            className="btn"
            onClick={() => {
              clearAuth()
              setTokenInput('')
              setMessage('Cleared')
            }}
          >
            Clear
          </button>
        </div>
        {message && <p className="muted">{message}</p>}
      </div>

      {adminMode && <AdminPairingCard />}

      <div className="card no-swipe">
        <strong>Enroll this device</strong>
        <p className="muted small">Advanced: paste a one-use enrollment token if you are not using 6-digit pairing.</p>
        <label className="field">
          <span>Enrollment token</span>
          <input value={enrollInput} onChange={(e) => setEnrollInput(e.target.value)} placeholder="enroll_…" />
        </label>
        <button
          className="btn primary"
          onClick={async () => {
            try {
              const res = await fetch('/api/v1/enroll', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                  token: enrollInput.trim(),
                  hostname: 'lenovo-tab-one',
                  os: 'android',
                  arch: 'arm64',
                  agent_version: 'pwa-0.1.0',
                  role: 'kiosk',
                }),
              })
              const body = await res.json()
              if (!res.ok) throw new Error(body.error || res.statusText)
              setAuth(body.credential, 'kiosk')
              setTokenInput(body.credential)
              setRoleInput('kiosk')
              setMessage(`Enrolled device ${body.device_id}`)
              window.location.reload()
            } catch (e) {
              setMessage(String(e))
            }
          }}
        >
          Enroll as kiosk
        </button>
      </div>

      {adminMode && (
        <>
          <div className="card no-swipe">
            <strong>Create enrollment token</strong>
            <div className="btn-row">
              <button
                className="btn primary"
                onClick={async () => {
                  try {
                    const t = await client.createEnrollmentToken('agent', 'agent')
                    setCreatedToken(t.token)
                  } catch (e) {
                    setMessage(String(e))
                  }
                }}
              >
                Agent token
              </button>
              <button
                className="btn"
                onClick={async () => {
                  try {
                    const t = await client.createEnrollmentToken('kiosk', 'tablet')
                    setCreatedToken(t.token)
                  } catch (e) {
                    setMessage(String(e))
                  }
                }}
              >
                Kiosk token
              </button>
            </div>
            {createdToken && <code className="token-box">{createdToken}</code>}
          </div>

          <div className="card no-swipe">
            <strong>Per-host modules</strong>
            <div className="host-switcher">
              {hosts.map((h) => (
                <button
                  key={h.id}
                  className={h.id === selectedHost ? 'chip active' : 'chip'}
                  onClick={() => setSelectedHost(h.id)}
                >
                  {h.hostname}
                </button>
              ))}
            </div>
            {installed.length === 0 && <p className="muted">No modules installed on this host.</p>}
            {installed.map((inst) => {
              const cfg = (modules ?? []).find((m) => m.id === inst.id) || { id: inst.id, enabled: false }
              return (
                <label key={inst.id} className="toggle-row">
                  <div>
                    <div>{inst.name}</div>
                    <div className="muted small">
                      {inst.id} v{inst.version}
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={!!cfg.enabled}
                    onChange={(e) => {
                      const next = (modules ?? []).filter((m) => m.id !== inst.id)
                      next.push({ ...cfg, enabled: e.target.checked })
                      setModules(next)
                    }}
                  />
                </label>
              )
            })}
            <button
              className="btn primary"
              disabled={!selectedHost}
              onClick={async () => {
                try {
                  const cfg = await client.updateHostModules(selectedHost, modules)
                  setModules(cfg.modules)
                  setMessage(`Saved revision ${cfg.revision}`)
                } catch (e) {
                  setMessage(String(e))
                }
              }}
            >
              Save module toggles
            </button>
          </div>
        </>
      )}
    </div>
  )
}
