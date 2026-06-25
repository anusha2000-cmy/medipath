export default function ClarificationPrompt({ message, resolvedDrugs = [] }) {
  return (
    <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 shadow-sm">
      <div className="mb-2 flex items-center gap-2">
        <span className="flex h-8 w-8 items-center justify-center rounded-full bg-amber-100 text-amber-700">
          ?
        </span>
        <h2 className="text-lg font-semibold text-amber-900">We need a bit more detail</h2>
      </div>

      <p className="whitespace-pre-line leading-relaxed text-amber-900/90">{message}</p>

      {resolvedDrugs.length > 0 && (
        <p className="mt-4 text-sm text-amber-800">
          Resolved so far:{' '}
          <span className="font-medium">{resolvedDrugs.join(', ')}</span>
        </p>
      )}

      <p className="mt-4 text-sm text-amber-800">
        Update your description below and check again.
      </p>
    </div>
  )
}
