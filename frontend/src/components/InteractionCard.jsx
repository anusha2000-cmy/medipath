const SEVERITY_STYLES = {
  HIGH: 'bg-red-100 text-red-800 ring-red-200',
  MODERATE: 'bg-orange-100 text-orange-800 ring-orange-200',
  LOW: 'bg-yellow-100 text-yellow-800 ring-yellow-200',
}

function SeverityBadge({ severity }) {
  const styles = SEVERITY_STYLES[severity] || 'bg-slate-100 text-slate-700 ring-slate-200'

  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ring-1 ring-inset ${styles}`}
    >
      {severity}
    </span>
  )
}

export default function InteractionCard({ interaction }) {
  const { drugs, severity, pattern_type } = interaction

  return (
    <article className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-sm">
      <h3 className="font-medium text-slate-900">{drugs.join(' + ')}</h3>
      <div className="flex items-center gap-2">
        {pattern_type && (
          <span className="text-xs text-slate-500">{pattern_type.replace(/_/g, ' ')}</span>
        )}
        <SeverityBadge severity={severity} />
      </div>
    </article>
  )
}
