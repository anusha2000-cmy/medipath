import GraphViewer from './GraphViewer'
import ReasoningPath from './ReasoningPath'

const SEVERITY_STYLES = {
  HIGH: 'bg-red-100 text-red-800 ring-red-200',
  MODERATE: 'bg-orange-100 text-orange-800 ring-orange-200',
  LOW: 'bg-yellow-100 text-yellow-800 ring-yellow-200',
}

function SeverityBadge({ severity }) {
  const styles = SEVERITY_STYLES[severity] || 'bg-slate-100 text-slate-700 ring-slate-200'

  return (
    <span
      className={`inline-flex items-center rounded-full px-3 py-1 text-xs font-semibold uppercase tracking-wide ring-1 ring-inset ${styles}`}
    >
      {severity}
    </span>
  )
}

export default function InteractionSummary({ summary, resolvedDrugs = [] }) {
  if (!summary?.explanation) {
    return null
  }

  const { explanation, verified, overall_severity, paths = [] } = summary

  return (
    <article className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <SeverityBadge severity={overall_severity} />
        {verified && (
          <span className="text-xs font-medium text-teal-700">Verified against graph</span>
        )}
      </div>

      <h2 className="text-xl font-semibold text-slate-900">Interaction summary</h2>

      <p className="mt-4 leading-relaxed text-slate-700">{explanation}</p>

      {paths.length > 0 && (
        <div className="mt-6 space-y-4">
          <div>
            <p className="mb-3 text-xs font-medium uppercase tracking-wide text-slate-500">
              Combined interaction graph
            </p>
            <GraphViewer paths={paths} drugs={resolvedDrugs} />
          </div>

          {paths.length > 1 && (
            <details className="group rounded-xl border border-slate-100 bg-slate-50 open:bg-white">
              <summary className="cursor-pointer list-none px-4 py-3 text-sm font-medium text-teal-700 marker:content-none [&::-webkit-details-marker]:hidden">
                <span className="flex items-center justify-between gap-2">
                  Show individual paths ({paths.length})
                  <span className="text-slate-400 transition group-open:rotate-180">▾</span>
                </span>
              </summary>
              <div className="space-y-4 border-t border-slate-100 px-4 py-4">
                {paths.map((path, index) => (
                  <div key={`path-${index}`}>
                    <p className="mb-2 text-xs font-medium text-slate-500">
                      Path {index + 1}
                    </p>
                    <ReasoningPath path={path} drugs={resolvedDrugs} compact />
                  </div>
                ))}
              </div>
            </details>
          )}

          {paths.length === 1 && (
            <ReasoningPath path={paths[0]} drugs={resolvedDrugs} compact />
          )}
        </div>
      )}
    </article>
  )
}
