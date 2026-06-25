import GraphViewer from './GraphViewer'

function formatEdge(edgeType) {
  return edgeType.toLowerCase().replace(/_/g, ' ')
}

function NodePill({ label, emphasis = false }) {
  return (
    <span
      className={`rounded-lg px-2.5 py-1 font-medium ${
        emphasis ? 'bg-teal-50 text-teal-800' : 'bg-white text-slate-800 ring-1 ring-slate-200'
      }`}
    >
      {label}
    </span>
  )
}

function Arrow({ label, reverse = false }) {
  return (
    <span className="inline-flex items-center gap-1 text-xs uppercase tracking-wide text-slate-500">
      {reverse ? '←' : '→'}
      <span className="normal-case">{label}</span>
      {!reverse && '→'}
    </span>
  )
}

function SharedIntermediatePath({ stepA, stepB, sharedNode }) {
  return (
    <ol className="space-y-2 text-sm text-slate-700">
      <li className="flex flex-wrap items-center gap-2">
        <NodePill label={stepA.source} />
        <Arrow label={formatEdge(stepA.edge_type)} />
        <NodePill label={sharedNode} emphasis />
        <Arrow label={formatEdge(stepB.edge_type)} reverse />
        <NodePill label={stepB.source} />
      </li>
    </ol>
  )
}

function TextPath({ path }) {
  if (path.length === 2 && path[0].target === path[1].target) {
    return (
      <SharedIntermediatePath stepA={path[0]} stepB={path[1]} sharedNode={path[0].target} />
    )
  }

  return (
    <ol className="space-y-3 text-sm text-slate-700">
      {path.map((step, index) => (
        <li key={`${step.source}-${step.edge_type}-${step.target}-${index}`}>
          <div className="flex flex-wrap items-center gap-2">
            <NodePill label={step.source} />
            <Arrow label={formatEdge(step.edge_type)} />
            <NodePill label={step.target} emphasis={index === path.length - 1} />
          </div>
        </li>
      ))}
    </ol>
  )
}

export default function ReasoningPath({ path, drugs = [], compact = false }) {
  if (!path?.length) {
    return null
  }

  if (compact) {
    return (
      <div className="rounded-xl border border-slate-100 bg-slate-50 px-4 py-3">
        <TextPath path={path} />
      </div>
    )
  }

  return (
    <details className="group mt-5 rounded-xl border border-slate-100 bg-slate-50 open:bg-white">
      <summary className="cursor-pointer list-none px-4 py-3 text-sm font-medium text-teal-700 marker:content-none [&::-webkit-details-marker]:hidden">
        <span className="flex items-center justify-between gap-2">
          Show reasoning path
          <span className="text-slate-400 transition group-open:rotate-180">▾</span>
        </span>
      </summary>
      <div className="space-y-4 border-t border-slate-100 px-4 py-4">
        <GraphViewer path={path} drugs={drugs} />
        <div>
          <p className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">
            Step-by-step
          </p>
          <TextPath path={path} />
        </div>
      </div>
    </details>
  )
}
