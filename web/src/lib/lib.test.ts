import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { chartRows, columnTitle, formatCell, pickChart } from './chart'
import type { Result } from './db'
import { findHeader, columnNames, tableName, toCsv, trimSheet } from './files'
import { cleanSchema, extractSql, ident, SYSTEM } from './prompt'

const res = (cols: [string, string][], rows: (string | null)[][]): Result => ({ columns: cols.map(([name, type]) => ({ name, type })), rows, truncated: false })

describe('prompt', () => {
  it('uses the exact wording the model is trained on', () => {
    expect(readFileSync('../training/t2s.py', 'utf8')).toContain(`SYSTEM = "${SYSTEM}"`)
  })
  it('finds the SQL in a reply', () => {
    expect(extractSql('Here:\n```sql\nSELECT 1;\n```\nDone')).toBe('SELECT 1')
    expect(extractSql('SELECT 2; SELECT 3')).toBe('SELECT 2')
  })
  it('quotes odd names', () => {
    const r = new Set(['show'])
    expect([ident('city', r), ident('Unit Price', r), ident('show', r)]).toEqual(['city', '"Unit Price"', '"show"'])
  })
  it('cleans pasted structure', () => {
    expect(cleanSchema('-- hi\nCREATE TABLE `a` (\n id INT\n);\nINSERT INTO a VALUES (1);\nCREATE TABLE b (x INT)')).toBe('CREATE TABLE "a" ( id INT );\nCREATE TABLE b (x INT);')
    expect(() => cleanSchema('hello')).toThrow()
  })
})

describe('files', () => {
  it('makes safe, unique table names', () => {
    expect(tableName('Sales Report (2025).csv', [])).toBe('sales_report_2025')
    expect(tableName('2025.csv', [])).toBe('t_2025')
    expect(tableName('orders.csv', ['Orders'])).toBe('orders_2')
    expect(tableName('बिक्री.csv', []).length).toBeGreaterThan(0)
  })
  it('gives columns names the model can use unquoted', () => {
    expect(columnNames(['Monthly Salary', 'OrderID', 'Discount %', '2025', 'show', '', 'monthly salary', 'PIN'], new Set(['show']))).toEqual(
      ['monthly_salary', 'order_id', 'discount_percent', 'c_2025', 'show_value', 'column_6', 'monthly_salary_2', 'pin'])
    expect(columnNames(['बिक्री राशि'], new Set())).toEqual(['बिक्री_राशि'])
  })
  it('writes CSV safely', () => {
    expect(toCsv([['a,b', 'say "hi"', null], [new Date(Date.UTC(2025, 0, 5)), 2, true]])).toBe('"a,b","say ""hi""",\n2025-01-05,2,true')
  })
  it('finds the headings under a title', () => {
    const rows = trimSheet([['Sales report 2025', null, null], [null, null, null], ['id', 'city', 'amount'], [1, 'Pune', 5], [2, 'Agra', 6]])
    expect(findHeader(rows)).toEqual({ skipped: ['Sales report 2025'], data: [['id', 'city', 'amount'], [1, 'Pune', 5], [2, 'Agra', 6]] })
    const plain = [['a', 'b', 'c'], [1, null, null], [2, 3, 4]]
    expect(findHeader(plain)).toEqual({ data: plain, skipped: [] })
  })
  it('trims blank rows and columns', () => {
    expect(trimSheet([[null, null, null], [null, 'x', null], [null, 1, 2]])).toEqual([['x', 'column_2'], [1, 2]])
  })
})

describe('charts', () => {
  it('gives columns readable headings', () => {
    const seen = ['count_star()', 'avg(unit_price)', 'sum("Total Sales")', 'count(DISTINCT city)', 'returned_percent', 'sum((a * b))'].map(columnTitle)
    expect(seen).toEqual(['Count', 'Average unit price', 'Total Sales', 'Distinct city count', 'Returned percent', 'sum((a * b))'])
  })
  const months = Array.from({ length: 12 }, (_, i) => [String(i + 1), String(i * 10)])
  it('picks a sensible chart', () => {
    expect(pickChart(res([['month', 'BIGINT'], ['n', 'BIGINT']], months))).toEqual({ type: 'line', label: 0, value: 1 })
    expect(pickChart(res([['city', 'VARCHAR'], ['n', 'BIGINT']], [['A', '1'], ['B', '2']]))?.type).toBe('bar')
  })
  it('draws time in order, and leaves bars and month names alone', () => {
    const order = (name: string, type: string, labels: string[]) => {
      const r = res([[name, type], ['n', 'BIGINT']], labels.map((l) => [l, '1']))
      return chartRows(r, pickChart(r)!).map((x) => x[0])
    }
    expect(order('month', 'BIGINT', ['7', '11', '1', '10', '2', '3'])).toEqual(['1', '2', '3', '7', '10', '11'])
    expect(order('month', 'VARCHAR', ['2025-03', '2024-12', '2025-01', '2025-02', '2024-11', '2025-04'])[0]).toBe('2024-11')
    const names = ['January', 'February', 'March', 'April', 'May', 'June']
    expect(order('month', 'VARCHAR', names)).toEqual(names)
    expect(order('city', 'VARCHAR', ['Pune', 'Delhi'])).toEqual(['Pune', 'Delhi'])
  })
  it('leaves other results as tables', () => {
    expect(pickChart(res([['city', 'VARCHAR'], ['n', 'BIGINT']], [['A', '1'], ['A', '2']]))).toBeNull()
    expect(pickChart(res([['n', 'BIGINT']], [['1'], ['2']]))).toBeNull()
    expect(pickChart(res([['name', 'VARCHAR'], ['customer_id', 'BIGINT']], [['A', '1'], ['B', '2']]))).toBeNull()
  })
  it('keeps years, ids and very large numbers intact', () => {
    expect(formatCell('2025', 'BIGINT', 'year')).toBe('2025')
    expect(formatCell('12345678901234567890', 'HUGEINT', 'x')).toBe('12345678901234567890')
    expect(formatCell('53666.833333', 'DOUBLE', 'avg(monthly_salary)')).toBe((53666.83).toLocaleString())
    expect(formatCell(null, 'DOUBLE', 'x')).toBe('–')
  })
})

describe('model files', () => {
  it('point to one exact version once they are online', async () => {
    const { MODEL_HOME } = await import('../model.config')
    if (MODEL_HOME) expect(MODEL_HOME).toMatch(/^https:\/\/huggingface\.co\/[\w.-]+\/[\w.-]+\/resolve\/[0-9a-f]{40}$/)
  })
})
