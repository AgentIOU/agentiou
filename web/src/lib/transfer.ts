import type { Asset, Iou } from './data'

/* A transfer attached to an IOU. When someone lends crypto from their Agentic Wallet, the IOU's note ends with a short mark that says
   where that transfer is on the chain (its block and its place in the block). Any device can then read that one transaction and see for
   itself that the money went from the lender's wallet to the borrower's. The contract does not check this: it is the site's own check,
   made on the lender's device before the IOU is written and again on the borrower's device before they accept. */
export interface TxMark { block: number; index: number }
/** A plain transfer of USDT or BNB from one wallet to another, as read from the chain. */
export interface Sent extends TxMark { hash: string; from: string; to: string; asset: Asset; raw: string; amount: number; /** when its block was made, in ms */ time: number }

const TAIL = /(?:^| )_t([0-9a-z]{1,8})\.([0-9a-z]{1,4})$/
/** Bytes kept free at the end of a note for the mark: a space, "_t", the block, a dot, the place in the block. */
export const MARK_ROOM = 14
/** How old a transfer may be when an IOU is written for it. */
export const FRESH_MS = 24 * 3600_000

/** A note as the contract keeps it, split into what the person wrote and the mark, if it carries one. */
export function splitMemo(memo: string): { note: string; tx?: TxMark } {
  const m = memo.match(TAIL)
  if (!m) return { note: memo }
  const block = parseInt(m[1], 36), index = parseInt(m[2], 36)
  return Number.isSafeInteger(block) && block > 0 ? { note: memo.slice(0, m.index), tx: { block, index } } : { note: memo }
}
export const withMark = (note: string, tx: TxMark) => `${note}${note ? ' ' : ''}_t${tx.block.toString(36)}.${tx.index.toString(36)}`
export const sameMark = (a?: TxMark, b?: TxMark) => !!a && !!b && a.block === b.block && a.index === b.index

export type Misfit = '' | 'from' | 'to' | 'amount' | 'old' | 'used'
/** Does this transfer back this IOU? It must be the lender's own plain transfer to the borrower, of exactly the IOU's amount, made no more
 *  than a day before the IOU, and not already marked on an earlier IOU that still stands (a declined or cancelled one frees it again).
 *  `at` is when the IOU was made, or now for one being written. */
export function fits(sent: Sent, x: { id?: number; creditor: string; debtor: string; asset: Asset; raw: string; at: number }, others: Iou[]): { why: Misfit; usedIn?: number } {
  const eq = (a: string, b: string) => a.toLowerCase() === b.toLowerCase()
  if (!eq(sent.from, x.creditor)) return { why: 'from' }
  if (!eq(sent.to, x.debtor)) return { why: 'to' }
  if (sent.asset !== x.asset || sent.raw !== x.raw) return { why: 'amount' }
  if (x.at - sent.time > FRESH_MS || sent.time - x.at > 10 * 60_000) return { why: 'old' }
  const first = others.find((o) => o.id !== x.id && (x.id === undefined || o.id < x.id) && eq(o.creditor, x.creditor) && o.status !== 'Declined' && o.status !== 'Cancelled' && sameMark(o.tx, sent))
  return first ? { why: 'used', usedIn: first.id } : { why: '' }
}
/** Why a transfer cannot be used, in the site's words. */
export const MISFIT: Record<Exclude<Misfit, '' | 'used' | 'amount'>, string> = {
  from: 'This transfer is not from your Agentic Wallet.',
  to: 'This transfer went to a different address.',
  old: 'This transfer is older than 24 hours.',
}
export const ago = (t: number) => { const m = Math.max(0, Math.round((Date.now() - t) / 60_000)); return m < 1 ? 'just now' : m < 60 ? `${m} ${m === 1 ? 'minute' : 'minutes'} ago` : `${Math.round(m / 60)} ${Math.round(m / 60) === 1 ? 'hour' : 'hours'} ago` }
