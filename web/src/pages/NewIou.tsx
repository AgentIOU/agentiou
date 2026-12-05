import { useEffect, useMemo, useState } from 'react'
import { Search, Send, ShieldCheck } from 'lucide-react'
import { formatEther } from 'viem'
import { amt, BNB_USD, DEMO, LEVELS, ME, SAFE_TEXT, isAddr, levelOf, score, short, styleOf, usd } from '../lib/data'
import { useStore } from '../lib/store'
import { useFlows } from '../lib/flows'
import { wei } from '../lib/prompt'
import { KINDS, type Kind } from '../lib/kind'
import { MARK_ROOM, MISFIT, ago, fits, sameMark, type Sent } from '../lib/transfer'
import { hashesIn } from '../lib/proof'
import { Link } from '../lib/router'
import { Avatar } from '../components/art'
import { DemoChip, Dots, KindIcon, KindRows, RestrictedTag, Risk } from '../components/ui'
import { Mascot, type Pose } from '../components/fx'

/* /new: send a friend an IOU. It starts with how the money got to them: from my Agentic Wallet (the site finds that transfer on the chain
   and marks it on the IOU, so the friend's own device can check it), or another way (cash, a bank, a bill), which no chain can show. */
const GREEN = { background: '#3FBF8A1f', boxShadow: 'inset 0 0 0 1px #3FBF8A88', color: '#BFF0DC' }
/** The last transfer the site found on this visit, so leaving the form and coming back does not lose it. Kept in memory only: nothing is written to the device. */
let kept: { k: string; hash: `0x${string}` } | null = null
export default function NewIou() {
  const s = useStore()
  return s.draftKind ? <IouForm key={s.draftKind} kind={s.draftKind} /> : <PickKind />
}
/** Why I can't send an IOU at all right now, in one line; '' when I can. */
const blockedWhy = (s: ReturnType<typeof useStore>) => (s.restricted(ME) ? 'Your account is Restricted. Repay your overdue IOUs to send IOUs again.' : s.whyNotSend())
const RED = 'Fix the box marked in red first.'
function Blocked() {
  const s = useStore()
  return <div className="panel border-coral p-4 mt-5"><p className="text-coral font-semibold">{blockedWhy(s)}</p><Link to="me" className="btn btn-primary btn-sm mt-3">Open My IOUs</Link></div>
}
function PickKind() {
  const s = useStore(), meBlocked = !!s.whyNotSend()
  return (
    <div className="wrap pt-28 pb-16"><div className="max-w-[540px]">
      <div className="flex flex-wrap items-center gap-3"><h1 className="h2">Send a friend an IOU</h1><DemoChip /></div>
      <p className="lead mt-3">An IOU records what a friend owes you. First, how did the money get to them?</p>
      {meBlocked && <Blocked />}
      <div className="mt-7"><KindRows onPick={s.setDraftKind} disabled={meBlocked} /></div>
    </div></div>
  )
}
function IouForm({ kind }: { kind: Kind }) {
  const s = useStore(), f = useFlows(), wallet = kind === 'wallet'
  const [to, setTo] = useState(s.draftTo); const [asset, setAsset] = useState<'BNB' | 'USDT'>('USDT'); const [amount, setAmount] = useState(''); const [days, setDays] = useState('7'); const [memo, setMemo] = useState('')
  // From my Agentic Wallet: the transfer this IOU is for. The site finds it (a look back, or after Send), or the person names it by its transaction ID.
  const [sent, setSent] = useState<{ x: Sent; key: string } | null>(null); const [phase, setPhase] = useState<'idle' | 'looking' | 'ask'>('idle'); const [why, setWhy] = useState(''); const [open, setOpen] = useState(false); const [text, setText] = useState(''); const [busy, setBusy] = useState(false)
  const n = Number(amount), d = Number(days), bytes = new TextEncoder().encode(memo).length, addr = to.trim(), room = wallet ? 48 - MARK_ROOM : 48
  const friend = isAddr(addr) ? s.user(addr) : undefined
  const myLimit = LEVELS[levelOf(s.me) - 1].limit, meBlocked = !!s.whyNotSend(), friendBlocked = !!friend && s.restricted(friend.address)
  const known = useMemo(() => [...new Set(s.ious.filter((x) => x.creditor === ME || x.debtor === ME).map((x) => (x.creditor === ME ? x.debtor : x.creditor)))].map((a) => s.user(a)).filter((u) => u && u.nickname !== 'promise-mart').slice(0, 4), [s])
  const out = useMemo(() => s.ious.filter((x) => x.creditor === ME), [s.ious])
  // a transfer stays attached only while the boxes still say what it says, and only until an IOU carries its mark
  const key = `${addr.toLowerCase()}|${asset}|${amount}`, here = sent && sent.key === key ? sent.x : null
  const usedIn = here ? out.find((o) => o.status !== 'Declined' && o.status !== 'Cancelled' && sameMark(o.tx, here))?.id : undefined, mine = usedIn ? null : here
  const err = {
    to: addr && !isAddr(addr) ? "This doesn't look like a BNB Smart Chain address. Check every character." : addr.toLowerCase() === ME.toLowerCase() ? "You can't send an IOU to yourself." : '',
    amount: amount && !mine && !/^\d+(\.\d{1,6})?$/.test(amount) ? 'Use numbers only, up to 6 decimals.' : amount && !(n > 0) ? 'Enter an amount above zero.' : (asset === 'BNB' ? n * BNB_USD : n) > myLimit ? `Your level lets you ask for up to $${myLimit} at a time.` : '',
    days: !(d >= 1 && d <= 30 && Number.isInteger(d)) ? 'Choose 1 to 30 days.' : '',
    memo: bytes > room ? `Keep the note under ${room} bytes.` : !SAFE_TEXT.test(memo) ? "Use plain letters, numbers and . , ! ? ( ) ' - only." : '',
  }
  const notVerified = isAddr(addr) && !friend && !err.to
  const due = new Date(Date.now() + (d || 0) * 86400_000), dueT = due.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }), who = friend?.nickname ?? (isAddr(addr) ? short(addr) : 'your friend')
  const over = !!friend && (asset === 'BNB' ? n * BNB_USD : n) > LEVELS[levelOf(friend) - 1].limit - s.owed(friend.address)
  const base = isAddr(addr) && n > 0 && !Object.values(err).some(Boolean) && !meBlocked && !friendBlocked && !notVerified
  const ready = base && !over   // from my wallet: no money is sent unless the IOU can be written and the friend can accept it
  const ok = wallet ? ready && !!mine : base
  // a button that is switched off has its reason right beside it: what is missing, or which box holds a mistake ('' when nothing stands in the way)
  const need = meBlocked ? blockedWhy(s) : !addr ? "Add your friend's address first." : err.to || notVerified || friendBlocked ? RED : !amount ? 'Add the amount first.' : err.amount || (err.days || err.memo || (wallet && over) ? RED : '')
  const unfilled = !meBlocked && (!addr || (!amount && !(err.to || notVerified || friendBlocked)))   // boxes still empty, nothing wrong yet
  const attach = (x: Sent, k: string) => { setSent({ x, key: k }); setWhy(''); setPhase('idle'); setOpen(false); setText(''); kept = { k, hash: x.hash as `0x${string}` } }
  const demoSent = (): Sent => ({ hash: `0x${'5e'.repeat(32)}`, block: 71204000 + s.ious.length, index: 12, from: ME, to: addr, asset, raw: wei(n).toString(), amount: n, time: Date.now() })
  // the boxes changed: whatever was being looked for no longer applies
  useEffect(() => { setPhase('idle'); setWhy('') }, [key])
  // a transfer this device already found for these same boxes (the page was closed after Send): read it again, quietly
  useEffect(() => {
    if (!wallet || !ready || mine || DEMO) return
    let live = true
    void (async () => {
      try {
        if (kept?.k !== key) return
        const c = await import('../lib/chain'), [r, at] = await Promise.all([c.sentByHash(kept.hash), c.chainNow()])
        if (live && r.is === 'sent' && !fits(r.sent, { creditor: ME, debtor: addr, asset, raw: wei(n).toString(), at }, out).why) attach(r.sent, key)
      } catch { /* the chain did not answer: the two buttons still work */ }
    })()
    return () => { live = false }
  }, [wallet, ready, key, !!mine])   // eslint-disable-line react-hooks/exhaustive-deps
  /** "I already sent it": the site asks the chain for my latest transfers and takes the one that fits. If none does, it asks for the transaction ID. */
  const already = async () => {
    setWhy(''); setPhase('looking'); const k = key; let hit: Sent | undefined
    if (DEMO) await new Promise((r) => setTimeout(r, 600))
    else try { const c = await import('../lib/chain'), w = { creditor: ME, debtor: addr, asset, raw: wei(n).toString(), at: await c.chainNow() }; hit = (await c.recentSent(ME)).find((x) => !fits(x, w, out).why) } catch { /* the chain did not answer: the transaction ID still works */ }
    if (hit) attach(hit, k); else { setPhase('ask'); setOpen(true) }
  }
  const send = async () => {
    setWhy(''); let from = { nonce: 0, block: 0 }
    if (!DEMO) try { from = await (await import('../lib/chain')).standOf(ME) } catch { setWhy("We can't reach BNB Smart Chain right now. Try again."); return }
    const w = { creditor: ME, debtor: addr, asset, raw: wei(n).toString() }, k = key, others = out
    f.sendMoney(addr, who, asset, n,
      async () => { const c = await import('../lib/chain'), at = await c.chainNow(), hit = await c.findSent(ME, from.nonce, from.block, (x) => !fits(x, { ...w, at }, others).why); if (hit) attach(hit, k); return !!hit },
      () => attach(demoSent(), k))
  }
  const paste = async () => {
    const hs = hashesIn(text)
    if (!hs.length) { setWhy("We can't find a transaction ID in that. It starts with 0x and is 64 characters long."); return }
    setBusy(true); setWhy('')
    if (DEMO) { await new Promise((r) => setTimeout(r, 500)); setBusy(false); if (ready) { attach(demoSent(), key); setOpen(false); setText('') } else setWhy(`${need} In this demo any transaction ID counts as your transfer.`); return }
    let msg = 'none', used = 0
    try {
      const c = await import('../lib/chain'), at = await c.chainNow()
      for (const h of hs) {
        const r = await c.sentByHash(h)
        if (r.is !== 'sent') { msg = r.is; continue }
        const x = r.sent, m = fits(x, { creditor: ME, debtor: isAddr(addr) ? addr : x.to, asset: x.asset, raw: x.raw, at }, out)
        if (m.why) { msg = m.why; used = m.usedIn ?? 0; continue }
        // my own fresh transfer: the address, token and amount boxes now say what it says
        const a = formatEther(BigInt(x.raw)); setTo(x.to); setAsset(x.asset); setAmount(a); attach(x, `${x.to.toLowerCase()}|${x.asset}|${a}`); setOpen(false); setText(''); msg = ''; break
      }
    } catch { msg = 'down' }
    setBusy(false)
    if (msg) setWhy(msg === 'none' ? 'The chain does not have that transaction yet. Wait a few seconds and try again.' : msg === 'down' ? "We can't reach BNB Smart Chain right now. Try again." : msg === 'failed' ? 'That transaction failed, so no money moved.' : msg === 'used' ? `This transfer is already used in IOU No. ${used}.` : msg === 'from' || msg === 'to' || msg === 'old' ? MISFIT[msg] : 'That is not a plain transfer of USDT or BNB from a wallet.')
  }
  const submit = async () => {
    if (!ok) return
    if (mine && !DEMO) {
      // the mark names a place on the chain: that place must still hold this transfer, and the transfer must still be fresh, before it is written into the IOU
      try {
        const c = await import('../lib/chain'), [r, at] = await Promise.all([c.sentAt(mine), c.chainNow()])
        if (r.is !== 'sent' || r.sent.hash !== mine.hash) { setWhy('The chain is still settling. Wait a few seconds and press the button again.'); return }
        const m = fits(r.sent, { creditor: ME, debtor: addr, asset: mine.asset, raw: mine.raw, at }, out).why
        if (m) { setSent(null); setWhy(m === 'old' ? MISFIT.old : 'That transfer can no longer be used for this IOU. Send again, or paste another transaction ID.'); return }
      } catch { /* the chain did not answer just now; the transfer was read a moment ago, so the IOU can be written */ }
    }
    f.create(addr, asset, mine ? mine.amount : n, d, memo, mine ?? undefined)
  }
  const lk = 'btn-text underline underline-offset-4 text-[14px] font-bold'
  const steps: [string, string, Pose][] = wallet
    ? [['You send the money', 'From your Agentic Wallet straight to theirs. The site finds the transfer by itself.', 'coin'], ['You send the IOU', 'One transaction from your agent, gas only. Your transfer is marked on it.', 'wave'], ['Your friend accepts', 'Their Inbox shows the transfer as checked. Until they accept, you can cancel the IOU.', 'card'], [`They repay by ${dueT}`, 'The exact amount goes straight from their wallet to yours. They get Trust Score and XP for paying on time.', 'jump']]
    : [['You send it', 'One transaction from your agent. Gas only; no money moves.', 'wave'], ['Your friend accepts', 'It shows in their Inbox. Until they accept, you can cancel it.', 'card'], [`They repay by ${dueT}`, 'The exact amount goes straight from their wallet to yours.', 'coin'], ['Both records update', 'They get Trust Score and XP for paying on time. You get XP too.', 'jump']]
  return (
    <div className="wrap pt-28 pb-16 grid gap-12 lg:grid-cols-[minmax(0,540px)_1fr] items-start">
      <form className="min-w-0" onSubmit={(e) => { e.preventDefault(); void submit() }} noValidate>
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 mb-5" data-kind={kind}><span className="inline-flex items-center gap-2.5 font-semibold"><KindIcon kind={kind} size={30} />{KINDS[kind].name}</span><button type="button" className="btn-text underline underline-offset-4 text-[14px] text-muted" onClick={() => s.setDraftKind(null)}>Change</button></p>
        <div className="flex flex-wrap items-center gap-3"><h1 className="h2">Send a friend an IOU</h1><DemoChip /></div><p className="lead mt-3">{wallet ? 'Lend from your Agentic Wallet. The site finds your transfer on-chain and marks it on the IOU, so your friend can see the money arrived.' : 'Someone owes you? Write it down here. An IOU only records the debt: it sends no money. It becomes active when they accept.'}</p>
        {meBlocked && <Blocked />}
        <fieldset disabled={meBlocked} className={`min-w-0 ${meBlocked ? 'opacity-50' : ''}`}>
        <div className="mt-8"><label className="label" htmlFor="to"><span className="led text-amber mr-2">1</span>Who owes you</label><input id="to" className="input mono" placeholder="0x… their Agentic Wallet address" value={to} onChange={(e) => setTo(e.target.value)} autoComplete="off" spellCheck={false} aria-invalid={!!err.to || notVerified || friendBlocked} aria-describedby="to-h" />
          <p id="to-h" className={`hint ${err.to ? 'text-coral' : ''}`}>{err.to || 'Ask your friend for their address, or open their profile and press "Send an IOU". There is no search by name.'}</p>
          {known.length > 0 && !friend && <div className="flex flex-wrap items-center gap-2 mt-3"><span className="text-[14px] text-muted">People you have dealt with:</span>{known.map((u) => <button key={u!.address} type="button" className="chip cursor-pointer hover:border-chalk" onClick={() => setTo(u!.address)}><span className="flex items-center gap-1.5"><Avatar address={u!.address} score={score(u!)} level={levelOf(u!)} style={styleOf(u)} size={22} mini />{u!.nickname}</span></button>)}</div>}
          {friend && <div className="panel p-4 mt-3 flex items-center gap-4"><Avatar address={friend.address} score={score(friend)} level={levelOf(friend)} style={styleOf(friend)} size={56} mini /><div className="min-w-0"><p className="font-extrabold flex flex-wrap items-center gap-2">{friend.nickname}<span className="pill pill-leaf"><ShieldCheck size={14} aria-hidden />Agent ID holder</span>{friendBlocked && <RestrictedTag small />}</p>{friendBlocked && <p className="text-coral text-[14px] mt-1">This account has overdue IOUs and can't accept new ones until it repays.</p>}<p className="text-muted text-[14px] mt-1">Trust Score {score(friend)}, {LEVELS[levelOf(friend) - 1].name}, {friend.onTime} on-time repays, {friend.defaults} defaults. Room left on their limit: {usd(Math.max(0, LEVELS[levelOf(friend) - 1].limit - s.owed(friend.address)))}</p></div></div>}
          {notVerified && <p className="hint text-coral font-semibold">This user is not IOU Verified yet. They need an Agent ID and to get IOU Verified before you can send them an IOU.</p>}</div>
        <div className="grid grid-cols-[minmax(0,1fr)_auto] gap-3 mt-7"><div><label className="label" htmlFor="am"><span className="led text-amber mr-2">2</span>How much</label><input id="am" className="input" inputMode="decimal" placeholder="0.00" value={amount} onChange={(e) => setAmount(e.target.value.replace(/[^0-9.]/g, ''))} aria-invalid={!!err.amount || (wallet && over)} /></div>
          <fieldset><legend className="label">Token</legend><div className="flex rounded-xl border border-rule overflow-hidden h-11">{(['USDT', 'BNB'] as const).map((a) => <label key={a} className={`px-4 inline-flex items-center cursor-pointer font-semibold ${asset === a ? 'bg-chalk text-ink' : ''}`}><input type="radio" name="asset" className="sr-only" checked={asset === a} onChange={() => setAsset(a)} />{a}</label>)}</div></fieldset></div>
        <p className={`hint ${err.amount || over ? 'text-coral' : ''}`}>{err.amount || (over ? `This is more than the room left on ${who}'s limit, so they will not be able to accept it.` : asset === 'BNB' && n > 0 ? `≈ ${usd(n * BNB_USD)} at ${DEMO ? 'the demo price' : 'the current price'}` : 'They repay exactly this amount. No interest, no fees.')}</p>
        <div className="mt-7"><label className="label" htmlFor="dd"><span className="led text-amber mr-2">3</span>Pay back within</label><div className="flex flex-wrap items-center gap-2"><input id="dd" className="input" style={{ width: 88 }} inputMode="numeric" value={days} onChange={(e) => setDays(e.target.value.replace(/\D/g, ''))} aria-invalid={!!err.days} /><span className="mr-2">days</span>{[3, 7, 14, 30].map((q) => <button key={q} type="button" aria-pressed={d === q} onClick={() => setDays(String(q))} className={`chip cursor-pointer ${d === q ? 'chip-now' : ''}`}><span>{q} days</span></button>)}</div><p className={`hint ${err.days ? 'text-coral' : ''}`}>{err.days || `Due ${dueT}, your time`}</p></div>
        <div className="mt-7"><label className="label" htmlFor="me"><span className="led text-amber mr-2">4</span>What is it for</label><input id="me" className="input" placeholder="Lunch, bus fare, print shop" value={memo} onChange={(e) => setMemo(e.target.value)} aria-invalid={!!err.memo} /><p className={`hint ${err.memo ? 'text-coral' : ''}`}>{err.memo || `${bytes} of ${room} bytes. Public on-chain, so no private details.`}</p></div>
        {wallet && <section aria-labelledby="n-tr" className="panel p-5 mt-8" data-transfer={mine ? 'found' : !ready ? 'wait' : phase}>
          <h2 id="n-tr" className="text-[18px]">Your transfer</h2>
          {mine ? <p role="status" className="mt-3 flex gap-2.5 rounded-xl px-3.5 py-3 text-[15px]" style={GREEN}><ShieldCheck size={17} className="mt-0.5 shrink-0" aria-hidden /><span>Found your transfer: <b>{amt(mine)}</b> to {who}, {ago(mine.time)}.</span></p>
            : ready && phase === 'looking' ? <div className="mt-3"><Dots label="Looking for your transfer…" /></div>
            : <><p id="n-need" className={`mt-2 ${ready ? '' : 'text-muted'}`}>{!ready ? need : phase === 'ask' ? <>We can't find a transfer of <b>{amt({ amount: n, asset })}</b> to {who} among your latest ones.</> : <>Send <b>{amt({ amount: n, asset })}</b> to {who} now, or say you already sent it from your Agentic Wallet.</>}</p>
              <div className="flex flex-wrap gap-3 mt-3"><button type="button" className="btn btn-primary" disabled={!ready} aria-describedby={ready ? undefined : 'n-need'} onClick={send}><Send size={16} aria-hidden />{ready ? `Send ${amt({ amount: n, asset })}` : 'Send'}</button><button type="button" className="btn btn-secondary" disabled={!ready} aria-describedby={ready ? undefined : 'n-need'} onClick={already}><Search size={16} aria-hidden />I already sent it</button></div></>}
          {!mine && phase !== 'looking' && <div className="mt-3"><button type="button" className={lk} aria-expanded={open} onClick={() => setOpen(!open)}>Paste the transaction ID</button></div>}
          {open && !mine && phase !== 'looking' && <div className="mt-3"><label className="label" htmlFor="tx">Transaction ID, or your agent's answer</label><textarea id="tx" className="input mono min-h-[72px] py-3" placeholder="0x…" value={text} onChange={(e) => setText(e.target.value)} autoComplete="off" spellCheck={false} /><p className="hint">The address and amount boxes follow the transfer it names.</p><button type="button" className="btn btn-secondary btn-sm mt-3" disabled={busy || text.trim().length < 64} onClick={paste}>{busy ? 'Checking' : 'Check this transaction'}</button></div>}
          {usedIn && !why && <p className="hint" role="status">Your last transfer is now marked on IOU No. {usedIn}. Another IOU needs another transfer.</p>}
          {why && <p className="hint text-coral" role="alert">{why}</p>}
        </section>}
        <div className="panel p-5 mt-8"><h2 className="text-[18px]">Check before you send</h2><p className="mt-2">{(wallet ? ready : ok) ? <><b>{who}</b> promises to pay you <b className="money">{mine ? +mine.amount.toFixed(6) : n} {asset}</b> on or before <b>{dueT}</b>{memo && <> for "{memo}"</>}.</> : <span className="text-muted" id="n-lack">{unfilled ? 'Fill in the four boxes to see the promise in one sentence.' : need}</span>}</p>
          {wallet && ready && !mine && <p className="hint">The IOU can be written once your transfer is found.</p>}
          <button className="btn btn-primary btn-wrap mt-4" disabled={!ok}>Write the prompt for my agent</button></div>
        </fieldset>
        <Risk>{wallet ? "Send money only to someone you trust. If they don't accept the IOU, or don't repay, AgentIOU can't get the money back for you." : "Nobody guarantees repayment. If they don't pay, it shows on their record, but AgentIOU can't get the money back for you."}</Risk>
      </form>
      <aside className="grid gap-8 min-w-0">
        <section aria-labelledby="n-next"><h2 id="n-next" className="text-[20px]">What happens next</h2>
          <ol className="mt-4 grid gap-4 max-w-[440px]">{steps.map(([t, dd, pose], i) => <li key={i} className="flex gap-4 items-center"><Mascot pose={pose} className="w-14 shrink-0" /><div><p className="font-extrabold"><span className="led text-amber mr-2">{i + 1}</span>{t}</p><p className="text-muted text-[15px]">{dd}</p></div></li>)}</ol>
          <p className="hint mt-4">One IOU past due drops their level. Two past due, or one more than 7 days late, makes the account Restricted until it repays.</p></section>
      </aside>
    </div>
  )
}

