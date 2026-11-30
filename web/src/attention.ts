import type { HostSummary, ModuleDataView } from './api'
import type { BackupInfo } from './backup'
import { metricNumber, hostState, timeAgo } from './format'
import { failedServiceNames, hostServices } from './services'
import { hostIPChanges, ipChangeIsRecent } from './ipChange'
import { asOciData, collectOci, formatUsd, ociIsPayg, pickOciAll, reclaimLabel } from './oci'
import { diskHealthVisible, diskIsFailed, diskIsWarning, hostDiskHealth } from './diskHealth'
import { hostExpiry } from './expiry'

export type AttentionItem = {
  id: string
  tone: 'error' | 'warn'
  title: string
  detail?: string
  hostId: string
}

const MODULE_LABELS: Record<string, string> = {
  homebot: 'HomeBot',
  rusttools: 'RustTools',
  efttools: 'EFT Tools',
  mtalab: 'MTA Lab',
}

const OVERVIEW_MODULES = ['homebot', 'mtalab', 'rusttools', 'efttools'] as const
const BACKUP_MODULES = ['homebot', 'mtalab'] as const
const DISK_ALERT_PERCENT = 90
const MAX_ITEMS = 8

export function enabledView(host: HostSummary, moduleId: string): ModuleDataView | undefined {
  const on = (host.modules || []).some((m) => m.id === moduleId && m.enabled)
  if (!on) return undefined
  return host.module_data?.[moduleId]
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' ? (value as Record<string, unknown>) : null
}

function importantHomeBot(msg: string): boolean {
  return !/meal/i.test(msg)
}

function homeBotTone(msg: string): 'error' | 'warn' {
  return /google calendar/i.test(msg) ? 'error' : 'warn'
}

function runFailed(status: unknown): boolean {
  const s = String(status || '').toLowerCase()
  return s === 'failed' || s === 'error'
}

function backupItem(host: HostSummary, moduleId: string, data: Record<string, unknown>): AttentionItem | null {
  const raw = asRecord(data.backup) as BackupInfo | null
  if (!raw) return null
  const label = MODULE_LABELS[moduleId] || moduleId
  if (!raw.found) {
    return {
      id: `${host.id}:${moduleId}:backup`,
      tone: 'error',
      title: `${label} on ${host.hostname}: no backup`,
      detail: raw.error || undefined,
      hostId: host.id,
    }
  }
  if (!raw.stale) return null
  const age = raw.newest_at ? timeAgo(raw.newest_at) : raw.age_hours != null ? `${Math.round(raw.age_hours)}h ago` : 'old'
  return {
    id: `${host.id}:${moduleId}:backup`,
    tone: 'warn',
    title: `${label} on ${host.hostname}: backup ${age}`,
    hostId: host.id,
  }
}

function infoHubHostId(hosts: HostSummary[]): string {
  const named = hosts.find((h) => /rusttools/i.test(h.hostname || ''))
  return named?.id || hosts[0]?.id || ''
}

function infoHubBackupItem(hosts: HostSummary[], backup?: BackupInfo | null): AttentionItem | null {
  if (!backup) return null
  const hostId = infoHubHostId(hosts)
  if (!backup.found) {
    return {
      id: 'api:backup',
      tone: 'error',
      title: 'InfoHub: no database backup',
      detail: backup.error || undefined,
      hostId,
    }
  }
  if (!backup.stale) return null
  const age = backup.newest_at ? timeAgo(backup.newest_at) : backup.age_hours != null ? `${Math.round(backup.age_hours)}h ago` : 'old'
  return {
    id: 'api:backup',
    tone: 'warn',
    title: `InfoHub: backup ${age}`,
    hostId,
  }
}

function ociAttention(hosts: HostSummary[]): AttentionItem[] {
  const picked = pickOciAll(hosts)
  if (picked.length === 0) return []
  const items: AttentionItem[] = []
  const rolled = collectOci(hosts)
  const data = rolled?.data || {}

  for (const { host, view } of picked) {
    if (view.stale && !host.stale) {
      items.push({
        id: `${host.id}:oci:stale`,
        tone: 'error',
        title: `OCI on ${host.hostname}: collector overdue`,
        hostId: host.id,
      })
    }
    if (view.quality === 'error' && view.error) {
      items.push({
        id: `${host.id}:oci:error`,
        tone: 'error',
        title: `OCI on ${host.hostname}: ${view.error}`,
        hostId: host.id,
      })
    }
    const local = asOciData(view.data)
    for (const inst of local.instances || []) {
      if (inst.state === 'STOPPED') {
        items.push({
          id: `${host.id}:oci:stopped:${inst.name || inst.ocid}`,
          tone: 'error',
          title: `OCI ${inst.name || 'instance'} stopped`,
          hostId: host.id,
        })
        continue
      }
      if (ociIsPayg(local) || inst.reclaim?.payg_exempt) continue
      if (inst.reclaim?.risk === 'likely' || (inst.reclaim?.risk === 'possible' && !local.approximate)) {
        items.push({
          id: `${host.id}:oci:reclaim:${inst.name || inst.ocid}`,
          tone: 'warn',
          title: `OCI ${inst.name || 'instance'} ${reclaimLabel(inst.reclaim.risk)}`,
          hostId: host.id,
        })
      }
    }
  }

  if (data.cost?.billed && data.cost.month_usd != null) {
    const hostId = rolled?.host.id || picked[0].host.id
    items.push({
      id: `${hostId}:oci:billed`,
      tone: 'error',
      title: `OCI billed ${formatUsd(data.cost.month_usd)} this month`,
      hostId,
    })
  }

  for (const name of data.paid_shapes || []) {
    const hostId = rolled?.host.id || picked[0].host.id
    items.push({
      id: `${hostId}:oci:shape:${name}`,
      tone: 'error',
      title: `OCI paid shape: ${name}`,
      hostId,
    })
  }

  for (const breach of data.caps?.breaches || []) {
    if (data.approximate && (breach.label === 'Volume backups' || breach.id === 'Volume backups')) continue
    const hostId = rolled?.host.id || picked[0].host.id
    items.push({
      id: `${hostId}:oci:cap:${breach.id || breach.label}`,
      tone: 'warn',
      title: `OCI over cap: ${breach.label || breach.id} ${breach.used}/${breach.cap}`,
      hostId,
    })
  }

  return items
}

export function collectAttention(hosts: HostSummary[], apiBackup?: BackupInfo | null): AttentionItem[] {
  const items: AttentionItem[] = []

  const apiItem = infoHubBackupItem(hosts, apiBackup)
  if (apiItem) items.push(apiItem)
  items.push(...ociAttention(hosts))

  for (const host of hosts) {
    if (host.stale) {
      items.push({
        id: `${host.id}:host-stale`,
        tone: 'error',
        title: `${host.hostname} is stale`,
        detail: timeAgo(host.last_seen_at),
        hostId: host.id,
      })
    }

    const disk = metricNumber(host.latest, 'disk.used_percent')
    if (disk != null && disk >= DISK_ALERT_PERCENT) {
      items.push({
        id: `${host.id}:disk`,
        tone: 'error',
        title: `${host.hostname} disk ${disk.toFixed(0)}%`,
        hostId: host.id,
      })
    }

    const smart = hostDiskHealth(host)
    if (diskHealthVisible(smart)) {
      for (const drive of smart.drives || []) {
        const label = drive.model || drive.name || 'disk'
        if (diskIsFailed(drive)) {
          items.push({
            id: `${host.id}:smart:${drive.name || label}`,
            tone: 'error',
            title: `${host.hostname}: ${label} failing`,
            hostId: host.id,
          })
        } else if (diskIsWarning(drive)) {
          items.push({
            id: `${host.id}:smart:${drive.name || label}`,
            tone: 'warn',
            title:
              drive.wear_percent != null && drive.wear_percent >= 80
                ? `${host.hostname}: ${label} ${Math.round(drive.wear_percent)}% worn`
                : `${host.hostname}: ${label} warm`,
            hostId: host.id,
          })
        }
      }
    }

    for (const exp of hostExpiry(host)) {
      if (exp.id === 'token:fcm') continue
      if (exp.expired || (exp.days_left != null && exp.days_left <= 7)) {
        items.push({
          id: `${host.id}:exp:${exp.id}`,
          tone: 'error',
          title: exp.expired
            ? `${host.hostname}: ${exp.name} expired`
            : `${host.hostname}: ${exp.name} expires in ${exp.days_left}d`,
          hostId: host.id,
        })
      } else if (exp.warning) {
        items.push({
          id: `${host.id}:exp:${exp.id}`,
          tone: 'warn',
          title:
            exp.days_left != null
              ? `${host.hostname}: ${exp.name} expires in ${exp.days_left}d`
              : `${host.hostname}: ${exp.name} expiring soon`,
          hostId: host.id,
        })
      }
    }

    const svc = hostServices(host)
    for (const name of failedServiceNames(svc).slice(0, 3)) {
      items.push({
        id: `${host.id}:svc:${name}`,
        tone: 'error',
        title: `${host.hostname}: ${name} down`,
        hostId: host.id,
      })
    }
    if (svc?.pending_reboot) {
      items.push({
        id: `${host.id}:reboot`,
        tone: 'warn',
        title: `${host.hostname} reboot pending`,
        hostId: host.id,
      })
    }
    if ((svc?.pending_updates ?? 0) > 0) {
      const n = svc!.pending_updates as number
      items.push({
        id: `${host.id}:win-updates`,
        tone: 'warn',
        title: n === 1 ? `${host.hostname}: 1 Windows update` : `${host.hostname}: ${n} Windows updates`,
        hostId: host.id,
      })
    }

    const state = hostState(host.latest)
    const network = asRecord(state?.network)
    const tailscale = asRecord(network?.tailscale)
    if (tailscale?.available && tailscale.online === false) {
      items.push({
        id: `${host.id}:tailscale`,
        tone: 'warn',
        title: `${host.hostname} Tailscale down`,
        hostId: host.id,
      })
    }

    const ips = hostIPChanges(host)
    if (ipChangeIsRecent(ips.public)) {
      items.push({
        id: `${host.id}:public-ip`,
        tone: 'warn',
        title: `${host.hostname} public IP changed`,
        detail: ips.public?.previous && ips.public.current ? `${ips.public.previous} → ${ips.public.current}` : undefined,
        hostId: host.id,
      })
    }
    if (ipChangeIsRecent(ips.local)) {
      items.push({
        id: `${host.id}:local-ip`,
        tone: 'warn',
        title: `${host.hostname} local IP changed`,
        detail: ips.local?.previous && ips.local.current ? `${ips.local.previous} → ${ips.local.current}` : undefined,
        hostId: host.id,
      })
    }

    const ups = enabledView(host, 'cyberpower')
    if (ups) {
      const upsData = asRecord(ups.data) || {}
      const upsStatus = asRecord(upsData.status)
      if (upsStatus?.on_battery) {
        const runtime = asRecord(upsData.battery)?.runtime_minutes
        items.push({
          id: `${host.id}:cyberpower:battery`,
          tone: 'error',
          title: `${host.hostname}: UPS on battery`,
          detail: typeof runtime === 'number' ? `${Math.round(runtime)}m remaining` : ups.error,
          hostId: host.id,
        })
      } else if (ups.quality === 'error') {
        items.push({
          id: `${host.id}:cyberpower:error`,
          tone: 'error',
          title: `UPS on ${host.hostname}: ${ups.error || 'error'}`,
          hostId: host.id,
        })
      }
    }

    const desk = enabledView(host, 'desk')
    if (desk) {
      const dd = asRecord(desk.data) || {}
      const oc = asRecord(dd.opencode)
      const chamber = asRecord(dd.openchamber)
      const ninfer = asRecord(dd.ninfer)
      const crd = asRecord(dd.chrome_remote_desktop)
      const leaks = [
        oc?.listen === 'leak' ? 'OpenCode' : '',
        chamber?.listen === 'leak' ? 'OpenChamber' : '',
        ninfer?.listen === 'leak' ? 'NInfer' : '',
      ].filter(Boolean)
      if (leaks.length) {
        items.push({
          id: `${host.id}:desk:leak`,
          tone: 'error',
          title: `${host.hostname}: ${leaks.join(', ')} listening off loopback`,
          hostId: host.id,
        })
      }
      if (ninfer?.http === true && ninfer.loaded === false) {
        items.push({
          id: `${host.id}:desk:model`,
          tone: 'warn',
          title: `${host.hostname}: NInfer up without Qwen 3.8 27B`,
          hostId: host.id,
        })
      } else if ((oc?.up || chamber?.up) && ninfer?.up === false) {
        items.push({
          id: `${host.id}:desk:ninfer`,
          tone: 'warn',
          title: `${host.hostname}: local model down`,
          hostId: host.id,
        })
      }
      if (crd?.installed && crd.state && crd.state !== 'online' && crd.state !== 'missing') {
        items.push({
          id: `${host.id}:desk:crd`,
          tone: 'warn',
          title: `${host.hostname}: Chrome Remote Desktop ${String(crd.state)}`,
          hostId: host.id,
        })
      }
    }

    const kestrel = enabledView(host, 'kestrel')
    if (kestrel) {
      const kd = asRecord(kestrel.data) || {}
      if (kd.listen_class === 'leak') {
        items.push({
          id: `${host.id}:kestrel:leak`,
          tone: 'error',
          title: `${host.hostname}: NInfer listening off loopback`,
          detail: typeof kd.listen_addr === 'string' ? kd.listen_addr : undefined,
          hostId: host.id,
        })
      } else if (kd.ninfer_up === false && (kd.opencode_up || kd.openchamber_up)) {
        items.push({
          id: `${host.id}:kestrel:client`,
          tone: 'warn',
          title: `${host.hostname}: OpenCode open, NInfer down`,
          hostId: host.id,
        })
      }
    }

    for (const moduleId of OVERVIEW_MODULES) {
      const view = enabledView(host, moduleId)
      if (!view) continue
      const label = MODULE_LABELS[moduleId] || moduleId
      const data = asRecord(view.data) || {}

      if (view.quality === 'error') {
        items.push({
          id: `${host.id}:${moduleId}:error`,
          tone: 'error',
          title: `${label} on ${host.hostname}: error`,
          detail: view.error,
          hostId: host.id,
        })
      } else if (view.stale && !host.stale) {
        items.push({
          id: `${host.id}:${moduleId}:stale`,
          tone: 'error',
          title: `${label} on ${host.hostname}: collector overdue`,
          hostId: host.id,
        })
      }

      if ((BACKUP_MODULES as readonly string[]).includes(moduleId)) {
        const backup = backupItem(host, moduleId, data)
        if (backup) items.push(backup)
      }

      if (moduleId === 'homebot') {
        const attention = Array.isArray(data.attention) ? data.attention : []
        for (const raw of attention) {
          const msg = String(raw || '').trim()
          if (!msg || !importantHomeBot(msg)) continue
          items.push({
            id: `${host.id}:homebot:${msg}`,
            tone: homeBotTone(msg),
            title: `${host.hostname}: ${msg}`,
            hostId: host.id,
          })
        }
      }

      if (moduleId === 'rusttools') {
        const health = asRecord(data.health)
        const fcm = asRecord(health?.fcm)
        if (fcm?.configured && fcm.expired) {
          items.push({
            id: `${host.id}:rusttools:fcm-expired`,
            tone: 'error',
            title: `${host.hostname}: Rust+ FCM expired`,
            detail: typeof fcm.label === 'string' ? fcm.label : undefined,
            hostId: host.id,
          })
        } else if (fcm?.configured && fcm.warning) {
          const days = typeof fcm.days_remaining === 'number' ? fcm.days_remaining : null
          items.push({
            id: `${host.id}:rusttools:fcm-warning`,
            tone: 'warn',
            title:
              days != null
                ? `${host.hostname}: Rust+ FCM expires in ${days}d`
                : `${host.hostname}: Rust+ FCM expiring soon`,
            detail: typeof fcm.label === 'string' ? fcm.label : undefined,
            hostId: host.id,
          })
        }
        const alarms = Array.isArray(data.recent_alarms) ? data.recent_alarms : []
        for (const raw of alarms) {
          const alarm = asRecord(raw)
          if (!alarm) continue
          const at = typeof alarm.last_triggered_at === 'string' ? alarm.last_triggered_at : ''
          if (!at) continue
          const ms = Date.parse(at)
          if (!Number.isFinite(ms) || Date.now() - ms > 30 * 60_000) continue
          const name = typeof alarm.name === 'string' && alarm.name.trim() ? alarm.name.trim() : 'Smart alarm'
          items.push({
            id: `${host.id}:rusttools:alarm:${alarm.id || name}`,
            tone: 'error',
            title: `${host.hostname}: ${name} triggered`,
            hostId: host.id,
          })
        }
      }

      if (moduleId === 'efttools') {
        const tls = asRecord(data.tls)
        const days = typeof tls?.days_left === 'number' ? tls.days_left : null
        if (tls?.expired) {
          items.push({
            id: `${host.id}:efttools:tls-expired`,
            tone: 'error',
            title: `${host.hostname}: EFT Tools TLS expired`,
            hostId: host.id,
          })
        } else if (tls?.warning) {
          items.push({
            id: `${host.id}:efttools:tls-warning`,
            tone: 'warn',
            title:
              days != null
                ? `${host.hostname}: EFT Tools TLS expires in ${days}d`
                : `${host.hostname}: EFT Tools TLS expiring soon`,
            hostId: host.id,
          })
        }
      }

      if (moduleId === 'mtalab') {
        const mobile = asRecord(data.mobile)
        const intervention = asRecord(data.intervention)
        if (mobile?.kill_switch) {
          items.push({
            id: `${host.id}:mtalab:kill`,
            tone: 'error',
            title: `${host.hostname}: MTA kill switch armed`,
            hostId: host.id,
          })
        } else if (intervention?.intervention_required && (mobile?.open_alerts as number | undefined) === 0) {
          items.push({
            id: `${host.id}:mtalab:intervention`,
            tone: 'error',
            title: `${host.hostname}: MTA intervention required`,
            hostId: host.id,
          })
        }
        if (runFailed(mobile?.last_run_status)) {
          items.push({
            id: `${host.id}:mtalab:run`,
            tone: 'error',
            title: `${host.hostname}: MTA last run failed`,
            hostId: host.id,
          })
        }
        const openAlerts = typeof mobile?.open_alerts === 'number' ? mobile.open_alerts : 0
        if (openAlerts > 0) {
          items.push({
            id: `${host.id}:mtalab:alerts`,
            tone: 'warn',
            title: `${host.hostname}: ${openAlerts} MTA alert${openAlerts === 1 ? '' : 's'}`,
            hostId: host.id,
          })
        }
        if (mobile?.budget_ok === false) {
          items.push({
            id: `${host.id}:mtalab:budget`,
            tone: 'warn',
            title: `${host.hostname}: MTA budget exceeded`,
            hostId: host.id,
          })
        }
      }
    }
  }

  items.sort((a, b) => (a.tone === b.tone ? 0 : a.tone === 'error' ? -1 : 1))
  return items.slice(0, MAX_ITEMS)
}
