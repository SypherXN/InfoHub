import { useEffect, useState } from 'react'
import {
  client,
  setAuth,
  type PairingCreateResponse,
  type PairingRequestSummary,
} from './api'

const sessionKey = 'infohub_pairing_session'

type PairingSession = Pick<PairingCreateResponse, 'request_id' | 'claim_token' | 'code' | 'expires_at'>

function loadSession(): PairingSession | null {
  try {
    const raw = sessionStorage.getItem(sessionKey)
    if (!raw) return null
    const parsed = JSON.parse(raw) as PairingSession
    if (!parsed.request_id || !parsed.claim_token || !parsed.code) return null
    if (parsed.expires_at && Date.parse(parsed.expires_at) < Date.now()) {
      sessionStorage.removeItem(sessionKey)
      return null
    }
    return parsed
  } catch {
    return null
  }
}

function saveSession(session: PairingSession | null) {
  if (!session) sessionStorage.removeItem(sessionKey)
  else sessionStorage.setItem(sessionKey, JSON.stringify(session))
}

function kioskIdentity() {
  const android = /android/i.test(navigator.userAgent)
  return {
    hostname: android ? 'lenovo-tab-one' : 'kiosk',
    os: android ? 'android' : 'web',
    arch: 'arm64',
    agent_version: 'pwa-0.1.0',
  }
}

function formatCode(code: string) {
  const digits = code.replace(/\D/g, '')
  if (digits.length !== 6) return code
  return `${digits.slice(0, 3)} ${digits.slice(3)}`
}

function remainingLabel(expiresAt: string) {
  const ms = Date.parse(expiresAt) - Date.now()
  if (!Number.isFinite(ms) || ms <= 0) return 'expired'
  const total = Math.ceil(ms / 1000)
  const m = Math.floor(total / 60)
  const s = total % 60
  return `${m}:${s.toString().padStart(2, '0')} left`
}

export function KioskPairingCard() {
  const [session, setSession] = useState<PairingSession | null>(loadSession)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [tick, setTick] = useState(0)

  useEffect(() => {
    if (!session) return
    const id = window.setInterval(() => setTick((n) => n + 1), 1000)
    return () => window.clearInterval(id)
  }, [session])

  useEffect(() => {
    if (!session) return
    let cancelled = false
    const poll = async () => {
      try {
        const res = await client.pollKioskEnrollment(session.request_id, session.claim_token)
        if (cancelled) return
        if (res.status === 'approved' && res.credential) {
          saveSession(null)
          setAuth(res.credential, res.role || 'kiosk')
          window.location.reload()
          return
        }
        if (res.status === 'expired' || res.status === 'denied' || res.status === 'claimed') {
          saveSession(null)
          setSession(null)
          setError(res.status === 'denied' ? 'Admin denied this request' : 'Code expired. Request a new one.')
        }
      } catch (e) {
        if (!cancelled) setError(String(e))
      }
    }
    void poll()
    const id = window.setInterval(() => void poll(), 2000)
    return () => {
      cancelled = true
      window.clearInterval(id)
    }
  }, [session])

  const requestCode = async () => {
    setBusy(true)
    setError('')
    try {
      const res = await client.requestKioskEnrollment(kioskIdentity())
      const next: PairingSession = {
        request_id: res.request_id,
        claim_token: res.claim_token,
        code: res.code,
        expires_at: res.expires_at,
      }
      saveSession(next)
      setSession(next)
    } catch (e) {
      setError(String(e))
    } finally {
      setBusy(false)
    }
  }

  const expired = session ? remainingLabel(session.expires_at) === 'expired' : false
  void tick

  return (
    <div className="card no-swipe">
      <strong>Request enrollment</strong>
      <p className="muted small">
        This tablet shows a 6-digit code. Approve it from Settings on an admin device — no long token to type.
      </p>
      {!session || expired ? (
        <button className="btn primary" disabled={busy} onClick={() => void requestCode()}>
          {busy ? 'Requesting…' : 'Request enrollment'}
        </button>
      ) : (
        <>
          <div className="pairing-code" aria-label="Enrollment code">
            {formatCode(session.code)}
          </div>
          <p className="muted" style={{ textAlign: 'center' }}>
            Waiting for admin approval · {remainingLabel(session.expires_at)}
          </p>
          <button className="btn" disabled={busy} onClick={() => void requestCode()}>
            Request a new code
          </button>
        </>
      )}
      {error && <p className="muted">{error}</p>}
    </div>
  )
}

export function AdminPairingCard() {
  const [code, setCode] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [requests, setRequests] = useState<PairingRequestSummary[]>([])

  const refresh = async () => {
    try {
      const res = await client.listEnrollRequests()
      setRequests(res.requests ?? [])
    } catch (e) {
      setMessage(String(e))
    }
  }

  useEffect(() => {
    void refresh()
    const id = window.setInterval(() => void refresh(), 4000)
    return () => window.clearInterval(id)
  }, [])

  const approve = async () => {
    setBusy(true)
    setMessage('')
    try {
      const res = await client.approveEnrollRequest(code)
      setMessage(`Approved ${res.hostname}`)
      setCode('')
      await refresh()
    } catch (e) {
      setMessage(String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card no-swipe">
      <strong>Approve kiosk</strong>
      <p className="muted small">Type the 6-digit code shown on the tablet.</p>
      <label className="field">
        <span>Pairing code</span>
        <input
          className="pairing-code-input"
          value={code}
          onChange={(e) => setCode(e.target.value.replace(/[^\d\s]/g, '').slice(0, 7))}
          inputMode="numeric"
          autoComplete="one-time-code"
          placeholder="123 456"
          maxLength={7}
        />
      </label>
      <div className="btn-row">
        <button className="btn primary" disabled={busy || code.replace(/\D/g, '').length !== 6} onClick={() => void approve()}>
          Approve
        </button>
        <button className="btn" onClick={() => void refresh()}>
          Refresh
        </button>
      </div>
      {requests.length > 0 && (
        <ul className="plain-list" style={{ marginTop: 12 }}>
          {requests.map((r) => (
            <li key={r.id}>
              {r.hostname} · {r.status}
              {r.os ? ` · ${r.os}` : ''}
            </li>
          ))}
        </ul>
      )}
      {message && <p className="muted">{message}</p>}
    </div>
  )
}
