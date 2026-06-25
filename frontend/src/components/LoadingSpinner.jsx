function LoadingSpinner() {
  return (
    <div className="flex flex-col items-center justify-center gap-4 py-16">
      <div
        className="h-10 w-10 animate-spin rounded-full border-4 border-teal-100 border-t-teal-600"
        role="status"
        aria-label="Loading"
      />
      <p className="text-sm font-medium text-slate-600">Tracing interaction paths...</p>
    </div>
  )
}

export default LoadingSpinner
