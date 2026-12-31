import { describe, expect, it } from 'vitest'
import type { Result, Table } from './db'
import { currencies, formatters, moneyColumns, setsOrder, sortRows } from './format'
import { starters } from './starters'

const result = (columns: [string, string][], rows: (string | null)[][]): Result => ({ columns: columns.map(([name, type]) => ({ name, type })), rows, truncated: false }) as Result
const fix = (column: string, text: string, chosen: number | null = 0) => ({ id: `c:${column}`, kind: 'number', column, text, options: [], chosen })
const table = (fixes: unknown[]) => [{ name: 't', fixes }] as unknown as Table[]

describe('number formats', () => {
  it('remembers which columns were money', () => {
    const money = moneyColumns(table([fix('Amount', 'Read as amounts in ₹, for example ₹1,200 became 1200.'), fix('fee', 'Read as amounts in $.'), fix('qty', 'Read as numbers.'), fix('off', 'Read as amounts in ₹.', null)]))
    expect([...money]).toEqual([['amount', '₹'], ['fee', '$']])
  })
  it('puts the symbol on money only', () => {
    const money = new Map([['amount', '₹']])
    const symbol = (sql: string, name: string) => currencies(sql, result([[name, 'DOUBLE']], [['1']]), money)[0]
    expect(symbol('SELECT SUM(amount) FROM t', 'sum(amount)')).toBe('₹')
    expect(symbol('SELECT city, ROUND(AVG(t.amount), 2) AS typical FROM t', 'typical')).toBe('₹')
    expect(symbol('SELECT "amount" FROM t', 'amount')).toBe('₹')
    expect(symbol('SELECT COUNT(amount) FROM t', 'count(amount)')).toBeNull()
    expect(symbol('SELECT COUNT(amount) AS n FROM t', 'n')).toBeNull()
    expect(symbol('SELECT 100.0 * SUM(amount) / 5 AS share FROM t', 'share')).toBeNull()
    expect(symbol('SELECT SUM(amount) / SUM(cost) AS ratio FROM t', 'ratio')).toBeNull()
    expect(symbol('SELECT sum(amount_paid) AS x FROM t', 'x')).toBeNull()
  })
  it('uses the same decimals down a column', () => {
    const r = result([['avg', 'DOUBLE'], ['n', 'BIGINT'], ['year', 'BIGINT'], ['rate', 'DOUBLE']], [['2396.031', '1200', '2025', '0.0312'], ['1881.5', '7', '2024', '0.5'], [null, null, null, null]])
    const f = formatters(r, ['₹'])
    expect(r.rows.map((x) => f[0](x[0]))).toEqual(['₹2,396.03', '₹1,881.50', '–'])
    expect([f[1]('1200'), f[2]('2025'), f[3]('0.0312'), f[3]('0.5')]).toEqual(['1,200', '2025', '0.0312', '0.5000'])
  })
})

describe('sorting', () => {
  it('knows when the query sets the order', () => {
    expect(setsOrder('SELECT a, sum(b) FROM t GROUP BY a')).toBe(false)
    expect(setsOrder('SELECT a, rank() OVER (ORDER BY b) FROM t')).toBe(false)
    expect(setsOrder("SELECT a FROM t WHERE a = 'order by'")).toBe(false)
    expect(setsOrder('SELECT a FROM t\nORDER  BY a')).toBe(true)
  })
  it('keeps blanks last both ways', () => {
    const rows = [['a', '2'], ['b', null], ['c', '10']]
    expect(sortRows(rows, 1, 'high').map((r) => r[0])).toEqual(['c', 'a', 'b'])
    expect(sortRows(rows, 1, 'low').map((r) => r[0])).toEqual(['a', 'c', 'b'])
  })
})

describe('starter questions', () => {
  it('uses the file’s own columns', () => {
    const t = { name: 't', fixes: [], columns: [['order_id', 'BIGINT'], ['sold_on', 'DATE'], ['branch', 'VARCHAR'], ['customer', 'VARCHAR'], ['qty', 'BIGINT']].map(([name, type]) => ({ name, type })) } as unknown as Table
    expect(starters(t, new Map([['branch', 4], ['customer', 900]]))).toEqual(['What is the total qty for each branch?', 'How many rows are there for each branch?', 'What was the total qty in each month?', 'What is the average qty?'])
    const paid = { ...t, columns: [...t.columns, { name: 'amount', type: 'BIGINT' }] } as Table
    expect(starters(paid, new Map())).toContain('What is the average amount?')
    expect(starters({ ...t, columns: [] }, new Map())).toEqual(['How many rows are there?'])
  })
})
