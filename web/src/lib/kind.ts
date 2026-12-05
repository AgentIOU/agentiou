/* The two ways an IOU starts: the money went from my Agentic Wallet (the site finds that transfer on the chain and marks it on the IOU),
   or it was paid another way (cash, a bank, a bill covered for them), which no chain can show. */
export type Kind = 'wallet' | 'other'
export const KINDS: Record<Kind, { name: string; line: string; tip: string }> = {
  wallet: { name: 'From my Agentic Wallet', line: 'USDT or BNB you sent them. The site checks it on-chain.', tip: 'Use this when you lend crypto. Send it from your Agentic Wallet, here or before you come. The site finds the transfer on-chain, and your friend sees "Checked" on the IOU.' },
  other: { name: 'Paid another way', line: 'Cash, bank, or a bill you covered.', tip: 'Use this when your friend owes you for cash, a bank transfer or a bill you paid. The IOU records it. Your friend should make sure they got the money before they accept.' },
}
