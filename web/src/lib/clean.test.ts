import { readFileSync } from 'node:fs'
import { beforeEach, describe, expect, it, vi } from 'vitest'

// Run the website's real import code, with DuckDB's Node build in place of the browser worker.
vi.mock('@duckdb/duckdb-wasm', async () => (await import('./duckdb-node')).nodeDuckDb())
vi.stubGlobal('Worker', class {})

const { addCsvText, addFile, changeType, clearTables, listTables, schemaText, select, setFix } = await import('./db')
const load = async (csv: string) => { await addCsvText(csv, 't'); return (await listTables())[0] }
const column = async (c: string) => (await select(`SELECT ${c} FROM t`)).rows.map((r) => r[0])
const type = (t: Awaited<ReturnType<typeof load>>, c: string) => t.columns.find((x) => x.name === c)?.type
beforeEach(clearTables)

describe('tidying on import', () => {
  it('leaves clean data alone', async () => {
    const t = await load('id,city,amount,day\n1,Pune,2.5,2025-01-31\n2,Delhi,3,2025-02-01\n3,Agra,,2025-02-02\n4,Pune,1,2025-02-03')
    expect(t.fixes).toEqual([])
    expect(t.columns.map((c) => c.type)).toEqual(['BIGINT', 'VARCHAR', 'DOUBLE', 'DATE'])
  })
  it('reads currency, Indian commas, negatives and percentages', async () => {
    const t = await load('a,b,c,d\n"₹1,00,000.50",10%,"Rs. 1,200",$5\n₹900,5.5%,Rs 30,"($1,250)"\n-,N/A,Rs.7,-$3')
    expect([type(t, 'a'), type(t, 'b'), type(t, 'c'), type(t, 'd')]).toEqual(['DOUBLE', 'DOUBLE', 'BIGINT', 'BIGINT'])
    expect(await column('a')).toEqual(['100000.5', '900.0', null])
    expect(await column('b')).toEqual(['10.0', '5.5', null])
    expect(await column('c')).toEqual(['1200', '30', '7'])
    expect(await column('d')).toEqual(['5', '-1250', '-3'])
  })
  it('never guesses at numbers that would lose meaning', async () => {
    const t = await load('zip,mixed,pct,eu,range,version\n02139,$5,5%,"1.234,56",1-2,1.2.3\n10001,€6,6,"2,5",3-4,1.2.4\n94105,£7,7%,"3,75",5-9,1.10.0')
    expect(t.columns.map((c) => c.type)).toEqual(Array(6).fill('VARCHAR'))
    expect(await column('zip')).toEqual(['02139', '10001', '94105'])
    expect(await column('range')).toEqual(['1-2', '3-4', '5-9'])
  })
  it('opens files in an older encoding, and files with uneven rows', async () => {
    await addFile(new File([new Uint8Array([...'name,n\nJos', '\xe9,1\nAna,2'].join('').split('').map((c) => c.charCodeAt(0)))], 't.csv'))
    expect(await column('name')).toEqual(['José', 'Ana'])
    await clearTables()
    await addFile(new File(['a,b,c\n1,2,3\n4,5\n6,7,8'], 't.csv'))
    expect(await column('a')).toEqual(['1', '4', '6'])
  })
  it('only suggests a change that would lose values', async () => {
    const t = await load(`n\n${Array.from({ length: 19 }, (_, i) => `"${i + 1},000"`).join('\n')}\nabout 5`)
    expect(type(t, 'n')).toBe('VARCHAR')
    expect(t.fixes[0]).toMatchObject({ kind: 'number', chosen: null })
    expect(t.fixes[0].text).toContain('about 5')
  })
  it('reads dates when the order is certain', async () => {
    const t = await load('a,b,c,d\n25/04/2025,"March 3rd, 2025",03-Jan-25,25/04/2025 14:30\n01/05/2025,"May 14, 2025",14-Feb-25,01/05/2025 09:05')
    expect([type(t, 'a'), type(t, 'b'), type(t, 'c')]).toEqual(['DATE', 'DATE', 'DATE'])
    expect(await column('a')).toEqual(['2025-04-25', '2025-05-01'])
    expect(await column('b')).toEqual(['2025-03-03', '2025-05-14'])
    expect(await column('c')).toEqual(['2025-01-03', '2025-02-14'])
    expect(await column('d')).toEqual(['2025-04-25 14:30:00', '2025-05-01 09:05:00'])
  })
  it('reads dates with 2- and 4-digit years in one column, and suggests when a few are odd', async () => {
    const t = await load(`a,b\n${Array.from({ length: 19 }, (_, i) => `1/${i + 1}/${i % 2 ? '18' : '2018'},${i + 1}/12/2020`).join('\n')}\n2/3/2019,soon`)
    expect((await column('a')).slice(12, 14)).toEqual(['2018-01-13', '2018-01-14'])
    expect(t.fixes.find((f) => f.column === 'b')).toMatchObject({ kind: 'date', chosen: null })
    expect(type(t, 'b')).toBe('VARCHAR')
  })
  it('reads old 2-digit years as the past', async () => {
    await load('d\n6/17/47\n12/25/99\n1/13/16')
    expect(await column('d')).toEqual(['1947-06-17', '1999-12-25', '2016-01-13'])
  })
  it('asks when a date could be read two ways', async () => {
    const t = await load('d,n\n03/04/2025,1\n05/06/2025,2')
    expect(type(t, 'd')).toBe('VARCHAR')
    expect(t.fixes[0].options.map((o) => o.label)).toEqual(['Read as day first', 'Read as month first'])
    await setFix('t', t.fixes[0].id, 0)
    expect(await column('d')).toEqual(['2025-04-03', '2025-06-05'])
    await setFix('t', t.fixes[0].id, 1)
    expect(await column('d')).toEqual(['2025-03-04', '2025-05-06'])
    await setFix('t', t.fixes[0].id, null)
    expect(await column('d')).toEqual(['03/04/2025', '05/06/2025'])
  })
  it('matches spellings and spaces, but keeps text that contains SQL-like letters', async () => {
    await load(`s,q\nPAID,x d\nPAID,x d\nPaid,x d\n Paid ,X D\nPending,it's x\nPaid,it's x\nPending,it's x\nNone,None\nNone,None`)
    expect(await column('s')).toEqual(['Paid', 'Paid', 'Paid', 'Paid', 'Pending', 'Paid', 'Pending', 'None', 'None'])
    expect(await column('q')).toEqual(['x d', 'x d', 'x d', 'x d', "it's x", "it's x", "it's x", 'None', 'None'])
  })
  it('leaves out a total row, then reads the column it had spoiled', async () => {
    const t = await load('id,amount\n1,"1,000"\n2,"2,000"\n3,"3,000"\nTotal,"6,000"')
    expect(t.rowCount).toBe(3)
    expect(type(t, 'id')).toBe('BIGINT')
    expect(await column('sum(amount)')).toEqual(['6000'])
    await setFix('t', 'total', null)
    expect((await listTables())[0].rowCount).toBe(4)
  })
  it('keeps repeated rows until told otherwise', async () => {
    const t = await load('a,b\n1,x\n1,x\n2,y')
    expect(t.rowCount).toBe(3)
    await setFix('t', 'duplicate', 0)
    expect((await listTables())[0].rowCount).toBe(2)
  })
  it('undoes a change exactly, keeps types the user picked, and hides the original table', async () => {
    const t = await load('n,m\n"1,000",1\n"2,000 ",2')
    await changeType('t', 'm', 'DOUBLE')
    await setFix('t', t.fixes[0].id, null)
    expect(await column('n')).toEqual(['1,000', '2,000 '])
    expect(type((await listTables())[0], 'm')).toBe('DOUBLE')
    expect(await schemaText()).not.toContain('kept')
    expect(await listTables()).toHaveLength(1)
  })
})

it('sends the prompt training used', async () => {
  await load('Order ID,City\n1,Pune\n2,Pune\n3,Delhi')
  expect(await schemaText()).toBe(readFileSync(new URL('../../../training/prompt_example.txt', import.meta.url), 'utf8').trim())
})
