// Made-up shop data, the same on every visit.
function random(seed: number) {
  let s = seed
  return () => {
    s = (s + 0x6d2b79f5) | 0
    let t = Math.imul(s ^ (s >>> 15), 1 | s)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

const PRODUCTS: [string, string, number][] = [
  ['Laptop', 'Electronics', 52000], ['Phone', 'Electronics', 21000], ['Headphones', 'Electronics', 2400],
  ['Desk', 'Furniture', 8200], ['Chair', 'Furniture', 4600], ['Lamp', 'Furniture', 1150],
  ['Backpack', 'Travel', 1900], ['Suitcase', 'Travel', 5400],
]
const CITIES = ['Mumbai', 'Delhi', 'Bengaluru', 'Chennai', 'Pune', 'Kolkata']

export function sampleTables(): Record<string, string> {
  const r = random(11)
  const pick = <T,>(a: T[], skew = 1) => a[Math.floor(r() ** skew * a.length)]
  const customers = ['customer_id,city,joined']
  for (let i = 1; i <= 80; i++) {
    const d = new Date(Date.UTC(2024, 0, 1 + Math.floor(r() * 365)))
    customers.push(`${i},${pick(CITIES, 1.4)},${d.toISOString().slice(0, 10)}`)
  }
  const orders = ['order_id,order_date,customer_id,product,category,quantity,price,returned']
  for (let i = 1; i <= 600; i++) {
    const day = Math.floor(365 * r() ** 0.8)
    const d = new Date(Date.UTC(2025, 0, 1 + day))
    const [p, c, price] = pick(PRODUCTS)
    const back = r() < (c === 'Electronics' ? 0.16 : c === 'Furniture' ? 0.09 : 0.05)
    orders.push([i, d.toISOString().slice(0, 10), 1 + Math.floor(r() * 80), p, c, 1 + Math.floor(r() * 4), Math.round(price * (0.9 + r() * 0.2)), back].join(','))
  }
  return { orders: orders.join('\n'), customers: customers.join('\n') }
}

export const EXAMPLES: { question: string; sql: string }[] = [
  {
    question: 'How did revenue change each month?',
    sql: "SELECT strftime(order_date, '%Y-%m') AS month, sum(quantity * price) AS revenue\nFROM orders\nGROUP BY month\nORDER BY month",
  },
  {
    question: 'Which cities bring in the most revenue?',
    sql: 'SELECT c.city, sum(o.quantity * o.price) AS revenue\nFROM orders o\nJOIN customers c ON o.customer_id = c.customer_id\nGROUP BY c.city\nORDER BY revenue DESC',
  },
  {
    question: 'What percentage of orders are returned in each category?',
    sql: 'SELECT category, round(100.0 * count(*) FILTER (WHERE returned) / count(*), 1) AS returned_percent\nFROM orders\nGROUP BY category\nORDER BY returned_percent DESC',
  },
  { question: 'How many orders were there in total?', sql: 'SELECT count(*) AS orders\nFROM orders' },
]
