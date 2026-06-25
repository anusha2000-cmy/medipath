import { useState } from 'react'
import { checkInteractions } from './api'
import SearchInput from './components/SearchInput'
import InteractionSummary from './components/InteractionSummary'
import InteractionCard from './components/InteractionCard'
import ClarificationPrompt from './components/ClarificationPrompt'
import LoadingSpinner from './components/LoadingSpinner'

export default function App() {
  const [userText, setUserText] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)

  async function handleSubmit() {
    const trimmed = userText.trim()
    if (!trimmed || loading) {
      return
    }

    setLoading(true)
    setError(null)

    try {
      const data = await checkInteractions(trimmed)
      setResult(data)
    } catch (err) {
      setResult(null)
      setError(err.message || 'Unable to check interactions. Please try again.')
    } finally {
      setLoading(false)
    }
  }

  const showClarification = result?.needs_clarification
  const interactions = result?.interactions ?? []
  const summary = result?.summary
  const hasResults = !showClarification && (summary || interactions.length > 0)
  const noInteractions =
    result && !showClarification && !summary && interactions.length === 0 && !loading

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
          <p className="text-sm font-semibold uppercase tracking-wider text-teal-600">
            MediPath
          </p>
          <h1 className="mt-2 text-3xl font-semibold text-slate-900 sm:text-4xl">
            Drug interaction checker
          </h1>
          <p className="mt-3 max-w-2xl text-slate-600">
            Describe your medications in everyday language. We trace known interaction
            pathways and explain what we find — always confirm with your doctor or
            pharmacist.
          </p>
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <SearchInput
            value={userText}
            onChange={setUserText}
            onSubmit={handleSubmit}
            disabled={loading}
          />
        </section>

        {loading && <LoadingSpinner />}

        {error && !loading && (
          <div
            className="mt-6 rounded-2xl border border-red-200 bg-red-50 px-5 py-4 text-sm text-red-800"
            role="alert"
          >
            {error}
          </div>
        )}

        {showClarification && !loading && (
          <div className="mt-6 space-y-4">
            <ClarificationPrompt
              message={result.clarification_message}
              resolvedDrugs={result.resolved_drugs}
            />
          </div>
        )}

        {hasResults && !loading && (
          <section className="mt-8 space-y-4">
            <div className="flex items-center justify-between gap-4">
              <h2 className="text-xl font-semibold text-slate-900">
                {interactions.length} interaction{interactions.length === 1 ? '' : 's'} found
              </h2>
              {result.resolved_drugs?.length > 0 && (
                <p className="text-sm text-slate-500">
                  Checked: {result.resolved_drugs.join(', ')}
                </p>
              )}
            </div>

            {summary && (
              <InteractionSummary
                summary={summary}
                resolvedDrugs={result.resolved_drugs ?? []}
              />
            )}

            {interactions.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-sm font-medium uppercase tracking-wide text-slate-500">
                  Interaction pairs
                </h3>
                {interactions.map((interaction, index) => (
                  <InteractionCard
                    key={`${interaction.drugs.join('-')}-${index}`}
                    interaction={interaction}
                  />
                ))}
              </div>
            )}
          </section>
        )}

        {noInteractions && (
          <div className="mt-6 rounded-2xl border border-slate-200 bg-white px-5 py-8 text-center shadow-sm">
            <p className="text-lg font-medium text-slate-900">No significant interactions found</p>
            <p className="mt-2 text-sm text-slate-600">
              {result.resolved_drugs?.length > 0
                ? `We checked ${result.resolved_drugs.join(', ')} against our knowledge graph.`
                : 'Try describing at least two medications.'}
            </p>
          </div>
        )}
      </main>

      <footer className="mx-auto max-w-3xl px-4 pb-10 text-center text-xs text-slate-400 sm:px-6">
        MediPath provides informational summaries only — not medical advice.
      </footer>
    </div>
  )
}
