/** What a trained model replies when the file doesn't hold the answer. Must match NOT_HERE in training/t2s.py. */
export const NOT_HERE = "SELECT 'not in this file' AS answer"
export const isNotHere = (sql: string) => sql.replace(/\s+/g, ' ').trim().toLowerCase() === NOT_HERE.toLowerCase()

/** The table columns a query reads, so people can see whether it looked at the right thing. */
export function columnsUsed(sql: string, tables: { columns: { name: string }[] }[]): string[] {
  const code = sql.replace(/'(?:[^']|'')*'/g, "''").replace(/--.*$/gm, '').replace(/\/\*[\s\S]*?\*\//g, ' ')
  const known = new Map(tables.flatMap((t) => t.columns.map((c) => [c.name.toLowerCase(), c.name] as const)))
  const found = new Set<string>()
  for (const m of code.matchAll(/"((?:[^"]|"")+)"|[\p{L}_][\p{L}\p{M}\p{N}_]*/gu)) {
    const name = known.get((m[1]?.replaceAll('""', '"') ?? m[0]).toLowerCase())
    const isAlias = /\bas\s+$/i.test(code.slice(0, m.index))
    const isFunction = !m[1] && /^\s*\(/.test(code.slice(m.index + m[0].length))
    if (name && !isAlias && !isFunction) found.add(name)
  }
  return [...found]
}
