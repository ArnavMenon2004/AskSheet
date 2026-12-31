import { isNumeric } from './chart'
import { select, type Table } from './db'
import { moneyColumns } from './format'

const NOT_AN_AMOUNT = /(^|_)(id|code|no|num|number|phone|mobile|pin|pincode|zip|year|month|day|lat|lon|latitude|longitude|rank|index)$/i
const LIKELY_AMOUNT = [/amount|total|sales|revenue|profit|income|salary|spend|budget|cost|price|value/i, /score|votes|points|quantity|qty/i]
const words = (name: string) => name.replaceAll('_', ' ')

/** Questions built from the table's own columns. `kinds` is how many different values each text column has. */
export function starters(table: Table, kinds: Map<string, number>): string[] {
  const amounts = table.columns.filter((c) => isNumeric(c.type) && !NOT_AN_AMOUNT.test(c.name))
  const money = moneyColumns([table])
  const amount = (amounts.find((c) => money.has(c.name.toLowerCase())) ?? amounts.find((c) => LIKELY_AMOUNT[0].test(c.name)) ?? amounts.find((c) => LIKELY_AMOUNT[1].test(c.name)) ?? amounts[0])?.name
  const groups = [...kinds].filter(([, n]) => n >= 2 && n <= 25).map(([name]) => name)
  const date = table.columns.find((c) => /^(DATE|TIMESTAMP)/.test(c.type))?.name
  const [first, second] = groups
  return [
    first && amount && `What is the total ${words(amount)} for each ${words(first)}?`,
    (second ?? first) && `How many rows are there for each ${words(second ?? first)}?`,
    date && amount && `What was the total ${words(amount)} in each month?`,
    amount && `What is the average ${words(amount)}?`,
    'How many rows are there?',
  ].filter((q): q is string => !!q).slice(0, 4)
}

export async function startersFor(table: Table): Promise<string[]> {
  const texts = table.columns.filter((c) => c.type === 'VARCHAR').slice(0, 30)
  const kinds = new Map<string, number>()
  if (texts.length) {
    const quoted = (s: string) => `"${s.replaceAll('"', '""')}"`
    const { rows } = await select(`SELECT ${texts.map((c) => `count(DISTINCT ${quoted(c.name)})`).join(', ')} FROM ${quoted(table.name)}`)
    texts.forEach((c, i) => kinds.set(c.name, Number(rows[0][i])))
  }
  return starters(table, kinds)
}
