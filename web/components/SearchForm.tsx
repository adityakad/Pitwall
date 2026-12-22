export function SearchForm({ defaultValue = "", autoFocus = false }: { defaultValue?: string; autoFocus?: boolean }) {
  // A plain GET form: works before JavaScript loads, and results have their own URL.
  return (
    <form className="search" action="/regulations/search" role="search">
      <label htmlFor="regulation-search" className="visually-hidden">
        Search the regulations
      </label>
      <input
        id="regulation-search"
        name="q"
        type="search"
        minLength={2}
        maxLength={200}
        required
        defaultValue={defaultValue}
        autoFocus={autoFocus}
        placeholder="Search by topic or article number, e.g. “safety car” or “B5.2.2”"
      />
      <button type="submit">Search</button>
    </form>
  );
}
