import { displayAddresses } from '../playitAddresses'

export default function TunnelAddresses({
  addresses,
  local,
}: {
  addresses?: string[]
  local?: string | null
}) {
  const rows = displayAddresses(addresses || [])
  if (rows.length === 0 && !local) return null
  return (
    <div className="addr-list">
      {rows.map((row) => (
        <div key={row.label} className="addr-row">
          <div className="muted small">{row.label}</div>
          <div className="addr-value">{row.value}</div>
        </div>
      ))}
      {local ? (
        <div className="addr-row">
          <div className="muted small">Local</div>
          <div className="addr-value">{local}</div>
        </div>
      ) : null}
    </div>
  )
}
