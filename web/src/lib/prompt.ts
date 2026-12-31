// The prompt must match training/t2s.py exactly, because the model is trained on that wording.
export const SYSTEM = 'You write DuckDB SQL. Reply with one SQL query and nothing else.'

export type Message = { role: 'system' | 'user' | 'assistant'; content: string }

export function messages(schema: string, question: string): Message[] {
  return [
    { role: 'system', content: `${SYSTEM}\n\n${schema}` },
    { role: 'user', content: question },
  ]
}

export function extractSql(text: string): string {
  const t = text.replace(/<think>[\s\S]*?<\/think>/g, '')
  const m = t.match(/```(?:sql|duckdb)?\s*([\s\S]*?)(?:```|$)/i)
  return (m ? m[1] : t).trim().split(';')[0].trim()
}

export function ident(name: string, reserved: ReadonlySet<string>): string {
  const plain = /^[A-Za-z_][A-Za-z0-9_]*$/.test(name) && !reserved.has(name.toLowerCase())
  return plain ? name : `"${name.replaceAll('"', '""')}"`
}

/** Tidy pasted CREATE TABLE statements. Throws a readable message if there are none. */
export function cleanSchema(text: string): string {
  const s = text
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/--.*$/gm, '')
    .replaceAll('`', '"')
    .match(/create\s+(?:temp(?:orary)?\s+)?table[\s\S]*?(?:;|$(?![\s\S]))/gi)
  if (!s) throw new Error('Paste at least one CREATE TABLE statement.')
  return s.map((t) => t.replace(/\s+/g, ' ').trim().replace(/;?$/, ';')).join('\n')
}
