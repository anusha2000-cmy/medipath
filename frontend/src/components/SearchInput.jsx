export default function SearchInput({ value, onChange, onSubmit, disabled, placeholder }) {
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit()
      }}
      className="space-y-4"
    >
      <label htmlFor="medication-input" className="block text-sm font-medium text-slate-700">
        Your medications
      </label>
      <textarea
        id="medication-input"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
        rows={4}
        placeholder={
          placeholder ||
          'e.g. I take warfarin for blood clots and aspirin daily, plus fluconazole for a yeast infection'
        }
        className="w-full resize-none rounded-xl border border-slate-200 bg-white px-4 py-3 text-slate-800 shadow-sm placeholder:text-slate-400 focus:border-teal-500 focus:outline-none focus:ring-2 focus:ring-teal-500/20 disabled:cursor-not-allowed disabled:opacity-60"
      />
      <button
        type="submit"
        disabled={disabled || !value.trim()}
        className="w-full rounded-xl bg-teal-600 px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-teal-700 focus:outline-none focus:ring-2 focus:ring-teal-500/40 disabled:cursor-not-allowed disabled:bg-slate-300 sm:w-auto"
      >
        Check interactions
      </button>
    </form>
  )
}
