import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@duckdb/duckdb-wasm', async () => (await import('./duckdb-node')).nodeDuckDb())
vi.stubGlobal('Worker', class {})
let sheets: unknown
vi.mock('read-excel-file/browser', () => ({ default: async () => sheets }))

const { addFile, clearTables, listTables, schemaText, select, setFix } = await import('./db')
const { columnsUsed, isNotHere, NOT_HERE } = await import('./used')
const open = async (csv: string, name = 't.csv') => { await addFile(new File([csv], name)); return (await listTables())[0] }
const heading = (t: Awaited<ReturnType<typeof open>>) => t.fixes.find((f) => f.kind === 'heading')
beforeEach(clearTables)

describe('uploads', () => {
  it('opens every sheet that has data as its own table', async () => {
    sheets = [{ sheet: 'Orders', data: [['Id', 'Total'], [1, 5], [2, 6]] }, { sheet: 'Notes', data: [['hello']] }, { sheet: 'Orders ', data: [['Id', 'Total'], [3, 5]] }]
    await addFile(new File(['x'], 'book.xlsx'))
    expect((await listTables()).map((t) => [t.name, t.rowCount])).toEqual([['orders', 2], ['orders_2', 1]])
  })
  it('gives repeated headings different names', async () => {
    expect((await open('Amount,Amount,amount,Name\n1,2,3,a\n4,5,6,b')).columns.map((c) => c.name)).toEqual(['amount', 'amount_1', 'amount_2', 'name'])
  })
  it('explains empty files instead of opening them', async () => {
    for (const s of ['', ' \n\n', ',,,\n,,,']) await expect(open(s)).rejects.toThrow('This file is empty.')
    await expect(open('a,b,c\n')).rejects.toThrow('only one row')
    expect(await listTables()).toEqual([])
  })
  it('leaves out sample values when a file is very wide, so it still fits', async () => {
    const h = Array.from({ length: 110 }, (_, i) => `Customer region for delivery number ${i}`)
    await open([h, h.map(() => 'North region'), h.map(() => 'South region')].map((r) => r.join(',')).join('\n'))
    const s = await schemaText()
    expect(s.length).toBeLessThan(8000)
    expect(s).not.toContain('/*')
  }, 30_000)
  it('returns no rows, rather than an error, when nothing matches', async () => {
    await open('a,b\n1,x\n2,y')
    expect((await select('SELECT * FROM t WHERE a = 99')).rows).toEqual([])
  })
})

describe('files without headings', () => {
  it('asks about the first row, keeps it on request, and can undo that', async () => {
    let t = await open('Asha,Pune,25,2025-01-02\nRavi,Pune,31,2025-01-03\nMeera,Delhi,28,2025-01-04')
    expect(t.rowCount).toBe(2)
    expect(heading(t)?.chosen).toBe(null)
    expect(heading(t)?.text).toContain('Asha, Pune, 25')
    await setFix('t', 'heading', 0)
    t = (await listTables())[0]
    expect([t.rowCount, t.columns.map((c) => `${c.name} ${c.type}`)]).toEqual([3, ['column_1 VARCHAR', 'column_2 VARCHAR', 'column_3 BIGINT', 'column_4 DATE']])
    await setFix('t', 'heading', null)
    t = (await listTables())[0]
    expect([t.rowCount, t.columns[0].name, heading(t)?.chosen]).toEqual([2, 'asha', null])
  })
  it('still tidies values after the first row is kept', async () => {
    await open('5,"₹1,000"\n6,"₹2,000"\n7,"₹3,000"')
    await setFix('t', 'heading', 0)
    expect((await select('SELECT sum(column_2) FROM t')).rows).toEqual([['6000']])
  })
  it('asks when most of the first row appears again below it', async () => {
    expect(heading(await open('Pune,Paid\nPune,Paid\nDelhi,Unpaid\nPune,Unpaid'))?.chosen).toBe(null)
  })
  it('does not question real headings', async () => {
    for (const s of ['name,city,age\nAsha,Pune,25\nRavi,Delhi,31', 'Country,2019,2020\nIndia,5,6\nJapan,7,8', 'id,1,2,3\n1,5,5,5\n2,4,4,4', 'name,city\nAsha,Pune\nRavi,Delhi', 'a,,c\n1,2,3\n4,5,6', 'plant,habit,climbing\nIvy,wild,climbing\nOak,wild,no']) {
      await clearTables()
      expect(heading(await open(s)), s).toBeUndefined()
    }
  })
})

describe('columns used', () => {
  const tables = [{ columns: ['product_name', 'calories', 'year', 'Order Id', 'price'].map((name) => ({ name })) }]
  it('lists the columns a query reads, not text, functions or new names', () => {
    expect(columnsUsed("SELECT calories FROM s WHERE product_name = 'price list'", tables)).toEqual(['calories', 'product_name'])
    expect(columnsUsed('SELECT year(d) AS price, sum("Order Id") FROM s -- calories', tables)).toEqual(['Order Id'])
    expect(columnsUsed('SELECT count(*) FROM s', tables)).toEqual([])
  })
  it('knows the reply for a question the file cannot answer', () => {
    expect(isNotHere(NOT_HERE.replace(' AS', '\n  as'))).toBe(true)
    expect(isNotHere('SELECT answer FROM t')).toBe(false)
  })
})
