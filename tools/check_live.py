"""The live website against a local chain that stands in for BNB Smart Chain.
The site writes each prompt; this test sends exactly the call the prompt describes (what the agent wallet would do),
then checks that the site moves on only when the chain shows it, and that every number on screen equals the contract's."""
import subprocess, sys, time, re, json, os, signal
from playwright.sync_api import sync_playwright
import os
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the repository folder
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
WRANGLER = os.environ.get("WRANGLER", "npx --yes wrangler@4")   # Cloudflare's local runner for the API function
ROOT=BASE; C=ROOT+"/contracts"; res=[]
def ok(name, cond, note=""): res.append(bool(cond)); print(("PASS " if cond else "FAIL ")+name+((" :: "+str(note)[:400]) if note and not cond else "")); sys.stdout.flush()
def node(*a): return subprocess.run(["node","live_chain.mjs",*map(str,a)],cwd=C,capture_output=True,text=True,timeout=120).stdout.strip().split("\n")[-1]
subprocess.run("pkill -f 'anvil.*8547'",shell=True); time.sleep(0.5)
anvil=subprocess.Popen([C+"/node_modules/@foundry-rs/anvil-linux-amd64/bin/anvil","--port","8547","--silent","--accounts","10","--code-size-limit","24576"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); time.sleep(2)
A=json.loads(node("setup")); ANA,BEN,CAT=A["ana"],A["ben"],A["cat"]
env=dict(os.environ,VITE_CONTRACT=A["contract"],VITE_MART=A["mart"],VITE_RPC="http://127.0.0.1:8547",VITE_ROUTER="hash")
b_=subprocess.run("npx vite build --mode preview --outDir dist-live && rm -f dist-live/_headers",shell=True,cwd=ROOT+"/web",env=env,capture_output=True,text=True); assert "built in" in b_.stdout+b_.stderr, b_.stdout[-400:]+b_.stderr[-400:]
srv=subprocess.Popen([sys.executable,"-m","http.server","4175","--bind","127.0.0.1"],cwd=ROOT+"/web/dist-live",stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); time.sleep(0.8)
U="http://127.0.0.1:4175/index.html#"
subprocess.run("pkill -f 'wrangler.*8791'",shell=True)
wr=subprocess.Popen(f"CI=1 WRANGLER_SEND_METRICS=false {WRANGLER} pages dev dist-live --port 8791 --ip 127.0.0.1 --binding RPC_URL=http://127.0.0.1:8547 --binding CONTRACT={A['contract']} --compatibility-date=2025-01-01",shell=True,cwd=ROOT+"/web",stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
import urllib.request, urllib.error
def api(path,method="GET"):
    req=urllib.request.Request("http://127.0.0.1:8791"+path,method=method)
    try:
        with urllib.request.urlopen(req,timeout=20) as r: return r.status,dict(r.headers),r.read().decode()
    except urllib.error.HTTPError as e: return e.code,dict(e.headers),e.read().decode()
for _ in range(60):
    try: api("/api/ping"); break
    except Exception: time.sleep(1)
def api_same(who,label):
    c=chain(who); st,h,body=api("/api/trust/"+who); j=json.loads(body) if st==200 else {}
    want=dict(verified=True,trustScore=c["score"],level=c["level"],limitUsd=c["limitCents"]/100,overdue=c["overdue"],restricted=c["restricted"],onTimeRepays=c["onTime"],late=c["late"])
    got={k:j.get(k) for k in want}
    ok(f"API {label}: the same numbers as the contract",st==200 and got==want and h.get("Access-Control-Allow-Origin")=="*",(st,got,want))
chain=lambda who: json.loads(node("user",who))
try:
  with sync_playwright() as p:
    b=p.chromium.launch(executable_path=CHROME,args=["--no-sandbox"]); ctx=b.new_context(viewport={"width":390,"height":844}); ctx.add_init_script("window.__snd=0;for(const k of['createOscillator','createBufferSource']){const f=AudioContext.prototype[k];AudioContext.prototype[k]=function(){window.__snd++;return f.apply(this,arguments)}}"); pg=ctx.new_page(); errs=[]; hosts=set()
    pg.on("console",lambda m: m.type=="error" and errs.append(m.text[:200])); pg.on("pageerror",lambda e: errs.append(str(e)[:300])); pg.on("request",lambda r: hosts.add(r.url.split("/")[2]))
    go=lambda name,wait=900: (pg.evaluate(f"location.hash='{name}'"), pg.wait_for_timeout(wait))
    main=lambda: pg.inner_text("main")
    def send_prompt(frm):
        pr=pg.locator("pre.code").inner_text()   # the prompt exactly as the visitor would copy it
        to=re.search(r"Call contract (0x[0-9a-fA-F]{40})",pr).group(1); data=re.search(r"^Calldata: (0x[0-9a-fA-F]+)$",pr,re.M).group(1); val=re.search(r"Value: ([\d.]+) BNB",pr).group(1)
        return node("send",frm,to,data,val)
    def confirm(expect="done",limit=30):
        pg.get_by_role("button",name="I confirmed in my agent").click(); end=time.time()+limit
        while time.time()<end:
            pg.wait_for_timeout(500); d=pg.locator("[role=dialog]")
            if expect=="done" and d.get_by_role("button",name="Done").count(): return True
            if expect=="step2" and d.get_by_role("button",name="Show prompt 2 of 2").count():   # the stop screen: step 1 is on-chain, the money has not moved
                stop_ok.append("1 of 2 done" in d.inner_text() and "The money has not moved yet" in d.inner_text() and d.locator("pre.code").count()==0)
                d.get_by_role("button",name="Show prompt 2 of 2").click(); pg.wait_for_timeout(300)
                return "Step 2 of 2" in d.inner_text() and d.locator("pre.code").count()==1 and d.get_by_role("button",name="Copy prompt 2 of 2").count()==1
            if expect=="slow" and "can't see it on-chain yet" in d.inner_text(): return True
        return False
    speed=[]; stop_ok=[]
    def act(frm, expect="done"):
        r=send_prompt(frm); t=time.time(); c=confirm(expect); speed.append(time.time()-t); return r=="success" and c
    done=lambda: (pg.get_by_role("button",name="Done").click(), pg.wait_for_timeout(300))
    def site():
        go("tasks",700); xp=int(re.sub(r"\D","",pg.locator("section:has(#t-xp) p.led").first.inner_text().split("+")[0]))   # the big number on the Your XP card
        go("me",700); t=main(); lab=pg.locator("[aria-label*='IOU Card']").first.get_attribute("aria-label")
        return dict(score=int(re.search(r"Trust Score (\d+)",t).group(1)), level=int(re.search(r"\bL(\d)\b",t).group(1)), limit=int(re.search(r"of \$(\d+) limit",lab).group(1)), avail=float(re.search(r"Available \$([\d.]+)",lab).group(1)), xp=xp, restricted="Restricted account" in lab)
    def same(label):
        c=chain(ANA); s=site(); want=dict(score=c["score"],level=c["level"],limit=c["limitCents"]//100,avail=round(max(0,c["limitCents"]-c["owedCents"])/100,2),xp=c["xp"],restricted=c["restricted"])
        ok(f"{label}: the site shows the contract's own numbers",s==want,f"site {s} chain {want}"); return c
    # ---- A. first visit, nothing saved: a guest reading the real chain
    pg.goto(U+"mart"); pg.wait_for_timeout(3000); t=main()
    ok("guest: the three shop offers come from the contract",all(x in t for x in ("Day one sticker","Night owl sticker","Good word sticker")) and t.count("100 of 100")==3,t[:300])
    ok("guest: nothing can be taken",all(x.is_disabled() for x in pg.get_by_role("button",name="Take on credit").all()) and pg.get_by_role("button",name="Take on credit").count()==3)
    demo=[]
    for n in ("home","mart","tasks","board","about","proof","legal"):
        go(n,600)
        if re.search(r"Demo data|demo ledger|In this demo|demo profile|Pre-deploy",pg.inner_text("body")): demo.append(n)
    ok("live site never says demo",not demo,demo); ok("footer says it is reading the chain","Reading BNB Smart Chain" in pg.inner_text("footer"))
    go("home",1500); gc=pg.locator("[aria-label*='IOU Card']").first; gc.scroll_into_view_if_needed(); gc.click(); pg.wait_for_timeout(1200); gt=main()
    ok("guest card back shows a dash for the join date, never Jan 1970","1970" not in gt and re.search(r"Member since\s*—",gt) is not None,gt[gt.find("Member since"):][:60])
    ok("the page names a share image for X and the icons",pg.evaluate("[document.querySelector('meta[property=\"og:image\"]')?.content, document.querySelector('meta[name=\"twitter:image\"]')?.content, !!document.querySelector('link[rel=apple-touch-icon]'), !!document.querySelector('link[href$=\"favicon.ico\"]')]")==["https://agentiou.pages.dev/og.png","https://agentiou.pages.dev/og.png",True,True])
    go("me"); ok("guest: My IOUs says to get IOU Verified first, and never says prove or connect a wallet","Get IOU Verified first" in main() and "Prove your wallet" not in main() and "no wallet connection" in main(),main()[:300])
    node("join",BEN,"ben")   # another member joins first, so member numbers can be checked
    keys=lambda: sorted(k for k in pg.evaluate("Object.keys(localStorage)") if k.startswith("agentiou.") and k not in ("agentiou.sound","agentiou.reduce"))
    guest=lambda: pg.locator("header").get_by_role("link",name="Get IOU Verified").count()==1 and pg.locator("header").get_by_role("link",name=re.compile("^My profile:")).count()==0
    def to_step4():
        go("start")
        for _ in range(3): pg.get_by_role("button",name="I did this").first.click(); pg.wait_for_timeout(150)
    def enter(addr):   # step 4: type the address; the site reads the chain for it
        pg.fill("#aw",addr); pg.get_by_role("button",name="Continue").click(); pg.wait_for_timeout(2200)
    def see(page):   # the prompt sits behind "See the prompt"; open it the way a visitor would
        if page.locator("pre.code").count()==0: page.get_by_role("button",name="See the prompt").click(); page.wait_for_timeout(200)
        return page.locator("pre.code").inner_text()
    prompt=lambda: see(pg)
    calldata=lambda: re.search(r"^Calldata: (0x[0-9a-fA-F]+)$",prompt(),re.M).group(1)
    def mine_within(sec=22):   # the site finds the transaction by itself and reloads as that wallet
        end=time.time()+sec
        while time.time()<end:
            pg.wait_for_timeout(700)
            try:
                if "agentiou.proof" in keys(): pg.wait_for_timeout(2600); return True
            except Exception: pass
        return False
    C_=A["contract"]
    # ---- B. a profile is never "mine" without a transaction from its own wallet that carries this device's mark
    pg.reload(); pg.wait_for_timeout(3500); go("tasks"); ok("Task Hub points to Open Trust for checking someone else",pg.locator("main").get_by_role("link",name="Check their record on Open Trust.").count()==1)
    go("u-"+BEN,1200); t=main()
    ok("a member's public profile shows the public numbers","ben" in t and "Trust Score" in t,t[:400])
    ok("looking at a profile saves nothing and the visitor stays a guest",keys()==[] and guest(),keys())
    to_step4(); pg.fill("#aw","not an address"); ok("a wrong address cannot be used",pg.get_by_role("button",name="Continue").is_disabled())
    enter(BEN); t=main(); shut=pg.locator("pre.code").count()==0 and pg.get_by_role("button",name="Copy prompt").count()==1; pr=prompt(); d0=calldata()
    ok("the step is three short lines and one Copy button; the prompt opens with See the prompt and closes again",shut and all(x in t for x in ("1. Copy the prompt.","2. Paste it in Binance AI Pro and confirm.","3. Come back here.")) and pg.get_by_role("button",name="Hide prompt").count()==1,t[-500:])
    pg.get_by_role("button",name="Hide prompt").click(); pg.wait_for_timeout(150); ok("closed again, the prompt is gone from the page",pg.locator("pre.code").count()==0)
    ok("a member's address: the site says who it is and offers to open the profile on this device","already IOU Verified as ben" in t and "Open your profile on this device" in t and pg.locator("#nn").count()==0,t[-500:])
    ok("the prompt is today's check-in with this device's mark on the end, to be sent as written","Function: checkIn()" in pr and "exactly as written" in pr and "transaction hash" in pr and d0.startswith("0x183ff085") and len(d0)==2+8+82 and d0[10:28]=="4147454e54494f5531",pr)
    ok("the page waits for the transaction","Waiting for your transaction" in t)
    ok("typing a member's address is not enough: still a guest, no address kept as mine",guest() and "agentiou.me" not in keys() and "agentiou.proof" not in keys(),keys())
    node("sendh",ANA,C_,d0); pg.wait_for_timeout(6500); ok("the same call from another wallet proves nothing",guest() and "agentiou.proof" not in keys(),keys())
    node("sendh",BEN,C_,"0x1c5d9faa"+"0"*62+"20"+"0"*63+"3"+"62656e".ljust(64,"0")); pg.wait_for_timeout(7000); ok("the wallet's own transaction without this device's mark proves nothing",guest() and "agentiou.proof" not in keys(),keys())
    node("sendh",BEN,C_,"0x1c5d9faa"+"0"*62+"20"+"0"*63+"3"+"62656e".ljust(64,"0")+"4147454e54494f5531"+"ab"*32); pg.wait_for_timeout(7000); ok("the wallet's own transaction with another device's mark proves nothing",guest() and "agentiou.proof" not in keys(),keys())
    pg.evaluate("(()=>{const n=Date.now.bind(Date);Date.now=()=>n()+16*60*1000})()"); pg.wait_for_timeout(5000)   # sixteen minutes pass on this device
    r=node("sendh",BEN,C_,d0); pg.wait_for_timeout(6500); ok("a request that has run out is closed, even when the right transaction then arrives",r.startswith("success") and "ran out after 15 minutes" in main() and guest(),main()[-300:])
    pg.get_by_role("button",name="Start again").click(); pg.wait_for_timeout(300); pg.reload(); pg.wait_for_timeout(2500)
    # an address that holds no Agent ID: the join is refused by the contract, the site warns before any prompt, and the refused transaction still proves whose wallet it is
    to_step4(); enter(CAT); t=main(); ok("address without an Agent ID: the site warns before any prompt","not joined yet" in t and "has no Agent ID yet" in t and pg.locator("pre.code").count()==0,t[-400:])
    pg.fill("#nn","cat"); pg.get_by_role("button",name="Make my prompt").click(); pg.wait_for_timeout(400); r=node("sendh",CAT,C_,calldata(),"legacy")
    ok("its own transaction is found, in the form the Agentic Wallet sends, and the wallet is proved on this device",r.startswith("reverted") and mine_within() and "Proved on this device" in main() and CAT in main(),(r,main()[-300:]))
    # someone edits the browser storage to point the kept proof at another member
    pg.evaluate("(()=>{const p=JSON.parse(localStorage.getItem('agentiou.proof'));p.wallet=%r;localStorage.setItem('agentiou.proof',JSON.stringify(p));localStorage.setItem('agentiou.me',%r)})()" % (BEN,BEN))
    pg.reload(); pg.wait_for_timeout(4500); ok("a kept proof pointed at another wallet does not hold: forgotten, guest again",guest() and keys()==[],keys())
    # the way round when the site cannot look for the transaction itself: paste its hash
    to_step4(); enter(CAT); pg.fill("#nn","cat"); pg.get_by_role("button",name="Make my prompt").click(); pg.wait_for_timeout(400)
    pg.evaluate("Object.defineProperty(document,'hidden',{get:()=>true,configurable:true})"); pg.wait_for_timeout(4500)   # the page believes it is in the background, so it does not look by itself
    h1=node("sendh",CAT,C_,calldata()).split()[-1]; hb=node("sendh",BEN,C_,d0).split()[-1]; pg.wait_for_timeout(5000); ok("while the page is in the background it does not look, so nothing is proved yet",guest() and "agentiou.proof" not in keys())
    pg.get_by_role("button",name="Paste the hash").click(); pg.fill("#th","my agent said: done!"); ok("no hash pasted: nothing to check",pg.get_by_role("button",name="Check this transaction").is_disabled())
    pg.fill("#th","Executed. Hash: "+hb); pg.get_by_role("button",name="Check this transaction").click(); pg.wait_for_timeout(3000); ok("another wallet's transaction pasted: refused","not from this wallet" in main() and guest(),main()[-300:])
    pg.fill("#th","Done.\nTransaction hash:\n"+h1[:30]+"​"+h1[30:]+"\nStatus: success"); pg.get_by_role("button",name="Check this transaction").click()
    ok("the wallet's own transaction, pasted as the agent's whole answer with an invisible character inside the hash, is accepted",mine_within(12) and "Proved on this device" in main(),main()[-300:])
    pg.get_by_role("button",name="Use a different address").click(); pg.wait_for_timeout(2500)
    ok("the proved wallet can be forgotten",keys()==[] and guest(),keys())
    # ---- C. join: one transaction joins and proves
    to_step4(); enter(ANA.lower()); t=main(); ok("a new address: not joined yet, and it holds an Agent ID so nothing warns","not joined yet" in t and "has no Agent ID yet" not in t,t[-300:])
    pg.fill("#nn","ana"); pg.get_by_role("button",name="Make my prompt").click(); pg.wait_for_timeout(400); pr=prompt()
    ok("the join prompt names the call and the nickname, and carries this device's mark",'Function: join(string), nickname = "ana"' in pr and "exactly as written" in pr and calldata()[-82:-64]=="4147454e54494f5531" and "Show me the preview and risks first. Do not execute until I confirm." in pr,pr)
    ok("asking is not enough: still a guest",guest() and keys()==["agentiou.ask"],keys())
    r=node("sendh",ANA,C_,calldata()); ok("join: the prompt sent as written joins, and the site finds the transaction by itself",r.startswith("success") and mine_within(),r)
    ok("the device keeps only the address, its proof and its seal",keys()==["agentiou.me","agentiou.proof","agentiou.seal"],keys())
    kept=pg.evaluate("[localStorage.getItem('agentiou.me'),localStorage.getItem('agentiou.proof'),localStorage.getItem('agentiou.seal')]")
    ok("the kept proof is the transaction itself, and the seal is not inside it",json.loads(kept[1])["v"]==2 and kept[2][2:] not in kept[1] and len(kept[2])==66,kept[1][:80])
    go("start",1500); ok("the page says the wallet is IOU Verified","You are IOU Verified" in main(),main()[:200])
    ok("after joining: header shows the profile, no join button",pg.locator("header").get_by_role("link",name=re.compile("^My profile: ana")).count()==1 and pg.locator("header").get_by_role("link",name="Get IOU Verified").count()==0)
    go("me"); ok("member numbers follow joining order (ben 1, ana 2)","Member No. 000002" in main(),main()[:200]); c=same("after join"); ok("join gives 50 XP, L1, $1",(c["xp"],c["level"],c["limitCents"])==(50,1,100))
    pg.reload(); pg.wait_for_timeout(3000); ok("after a reload the visitor is still a member, not a guest",pg.locator("header").get_by_role("link",name=re.compile("^My profile: ana")).count()==1 and "Guest" not in main())
    # ---- D. take on credit
    go("mart"); pg.get_by_role("button",name="Take on credit").first.click(); pg.wait_for_timeout(400)
    pr=pg.locator("pre.code").inner_text(); ok("the loan prompt says what arrives, from whom, and that nothing leaves my wallet","lends me 0.01 USDT from the shop ("+A["mart"] in pr and "within 1 day." in pr and "Nothing leaves my wallet" in pr,pr[:400])
    u0=int(node("usdt",ANA)); m0=int(node("usdt",A["mart"]))
    ok("take the 0.01 USDT loan",act(ANA)); done(); c=same("after taking an offer"); ok("the IOU is on the chain: 1 cent owed",c["owedCents"]==1)
    ok("the shop's 0.01 USDT really arrived in my wallet, and left the shop's",int(node("usdt",ANA))-u0==10**16 and m0-int(node("usdt",A["mart"]))==10**16,(int(node("usdt",ANA))-u0,))
    go("mart"); ok("stock went down on the shop page","99 of 100" in main() and "Sticker in your profile" in main())
    # ---- E. repay USDT in two steps
    go("me"); pg.get_by_role("button",name="Repay").first.click(); pg.wait_for_timeout(400)
    ok("repay step 1: the card moves to step 2 only when the approval is on-chain",act(ANA,"step2"))
    ok("between the two prompts a stop screen says 1 of 2 done and that the money has not moved; prompt 2 shows only after a tap",len(stop_ok)==1 and all(stop_ok),stop_ok)
    ok("repay step 2: finished when the repayment is on-chain",act(ANA)); done()
    c=same("after an on-time repay"); ok("on-time repay of a 1-day loan: XP 120 (50 + 30 + first-repay badge 25 + new person 15; no early bonus, a 1-day loan can never be 24 hours early), score 57, nothing owed",(c["xp"],c["score"],c["owedCents"],c["onTime"])==(120,57,0,1),c)
    ok("the shop has its money back and earned nothing",int(node("usdt",A["mart"]))==m0 and int(node("usdt",ANA))==u0)
    go("mart",1200); ok("the repaid loan is back in stock, and I keep the sticker",main().count("100 of 100")==3 and "Sticker in your profile" in main(),main()[:300])
    # ---- E2. a shop with no lending money left
    node("shop","0"); pg.reload(); pg.wait_for_timeout(3500); go("mart",900)
    ok("shop out of funds: the site says so and writes no prompt","The shop has no USDT to lend right now" in main() and all(x.is_disabled() for x in pg.get_by_role("button",name="Take on credit").all()))
    node("shop","9"); pg.reload(); pg.wait_for_timeout(3500); go("mart",900); ok("shop funded again: offers open",any(x.is_enabled() for x in pg.get_by_role("button",name="Take on credit").all()))
    # ---- F. check-in, claim, mint
    # the check-in is done as on a phone with its animations turned off (Android "Remove animations"): the sheet used to be in the page and fully transparent there
    SEEN="""(sel)=>{const e=document.querySelector(sel);if(!e)return 'missing';let o=1;for(let n=e;n&&n.nodeType===1;n=n.parentElement)o*=parseFloat(getComputedStyle(n).opacity);const r=e.getBoundingClientRect();
      return o>=0.99&&getComputedStyle(e).visibility==='visible'&&r.width>0&&r.height>0?'seen':'not seen, opacity '+o.toFixed(2)}"""
    pg.emulate_media(reduced_motion="reduce"); pg.wait_for_timeout(300)
    go("tasks"); pg.get_by_role("button",name="Check in").click(); pg.wait_for_timeout(500); v=pg.evaluate(SEEN,"[role=dialog]"); ok("phone with animations off: the check-in sheet can be seen",v=="seen" and pg.evaluate("document.documentElement.classList.contains('motion-off')"),v)
    ok("daily check-in",act(ANA)); v=pg.evaluate(SEEN,"[role=dialog]"); ok("phone with animations off: the finished sheet can be seen",v=="seen",v); done(); c=same("after check-in"); ok("check-in: +5 XP, day 1",(c["xp"],c["checkDays"])==(125,1))
    pg.emulate_media(reduced_motion="no-preference"); pg.wait_for_timeout(200)
    go("tasks"); ok("check-in is off for the rest of the day",pg.get_by_role("button",name="Come back tomorrow").is_disabled())
    pg.get_by_role("button",name=re.compile("^Claim")).first.click(); pg.wait_for_timeout(400); ok("claim a Common voucher",act(ANA)); done(); ok("voucher is in the pocket on-chain",chain(ANA)["pocket"][0]==1)
    go("tasks"); mint=[x for x in pg.get_by_role("button",name=re.compile("^Mint")).all() if x.is_enabled()]
    ok("a Common sticker can now be minted",len(mint)>=1)
    if mint: mint[0].click(); pg.wait_for_timeout(400); ok("mint with the voucher",act(ANA)); done(); ok("voucher used on-chain",chain(ANA)["pocket"][0]==0)
    # ---- G. the visitor says "confirmed" but never sent it
    go("mart"); pg.get_by_role("button",name="Borrow again").first.click(); pg.wait_for_timeout(400)
    pr=pg.locator("pre.code").inner_text(); late=(re.search(r"Call contract (0x[0-9a-fA-F]{40})",pr).group(1), re.search(r"^Calldata: (0x[0-9a-fA-F]+)$",pr,re.M).group(1), re.search(r"Value: ([\d.]+) BNB",pr).group(1))
    ok("sound is on for a first-time visitor",pg.evaluate("localStorage.getItem('agentiou.sound')") is None and pg.get_by_role("button",name="Turn sound off").count()>=1)
    ok("opening the card made a sound",pg.evaluate("window.__snd")>0)
    pg.get_by_role("button",name="I confirmed in my agent").click(); pg.wait_for_timeout(1500); snd0=pg.evaluate("window.__snd")
    ok("while it waits, the visitor can go straight back to the prompt",pg.get_by_role("button",name=re.compile("back to the prompt")).count()==1)
    t0=time.time(); slow=False
    while time.time()-t0<70 and not slow: pg.wait_for_timeout(500); slow="can't see it on-chain yet" in pg.locator("[role=dialog]").inner_text()
    ok(f"nothing sent: the card does not pretend, it says it cannot see it (after {time.time()-t0+1.5:.0f}s)",slow and time.time()-t0<50)
    ok("no sound at all while the card waits",pg.evaluate("window.__snd")==snd0,f"{pg.evaluate('window.__snd')-snd0} sounds")
    ok("nothing changed on-chain",chain(ANA)["owedCents"]==0)
    # the visitor was slow in the agent app: the call lands minutes later, and nobody presses anything on the card
    r=node("send",ANA,*late); t0=time.time(); fin=False
    while time.time()-t0<20 and not fin: pg.wait_for_timeout(500); fin=pg.locator("[role=dialog]").get_by_role("button",name="Done").count()==1
    ok(f"sent late: the card keeps looking and finishes by itself (in {time.time()-t0:.0f}s)",r=="success" and fin); done()
    # ---- H. send an IOU to a friend, who accepts
    go("new"); ok("New IOU asks first how the money got there",pg.locator("main [data-kinds]").count()==1 and pg.locator("#to").count()==0); pg.locator("main [data-kinds]").get_by_role("button",name="Paid another way",exact=True).click(); pg.wait_for_timeout(500)
    pg.fill("#to",BEN); pg.wait_for_timeout(400); ok("friend card shows the member read from the chain","ben" in main() and "Agent ID holder" in main())
    pg.fill("#to",CAT); pg.wait_for_timeout(300); ok("an address that has not joined is refused","not IOU Verified yet" in main())
    pg.fill("#to",BEN); pg.fill("#am","0.5"); pg.fill("#me","Lunch"); pg.get_by_role("button",name="Write the prompt for my agent").click(); pg.wait_for_timeout(400)
    ok("send an IOU to ben",act(ANA)); done(); go("me"); ok("it waits for ben to accept","To ben" in main() and "Waiting for accept" in main())
    node("call",BEN,"acceptIOU",json.dumps(["3n"])); t0=time.time()   # IOU 3: after the two shop IOUs
    while time.time()-t0<30 and "Owed to you\n1 active" not in main(): pg.wait_for_timeout(1000)   # no reload: the site's own 20-second refresh has to pick it up
    ok(f"after ben accepts, my page shows it as owed to me by itself (took {time.time()-t0:.0f}s)","Owed to you\n1 active" in main(),main()[200:700])
    # ---- I. overdue and Restricted, read from the chain
    go("mart",1200); tb=pg.locator("main").get_by_role("button",name=re.compile("^(Take on credit|Borrow again)$"))
    ok("two shop loans taken today: the third is off, with the reason",all(x.is_disabled() for x in tb.all()) and "You have taken 2 shop loans today" in main(),main()[:300])
    ok("borrowing the same offer twice gave one sticker",main().count("Sticker in your profile")==1)
    node("warp",86400); pg.reload(); pg.wait_for_timeout(3500); go("mart",1200)   # the next day on the chain's own calendar
    tb=[x for x in pg.get_by_role("button",name="Take on credit").all() if x.is_enabled()]; ok("next day the offers are open again",len(tb)>=1); tb[-1].click(); pg.wait_for_timeout(400); ok("take the 0.05 USDT loan",act(ANA)); done()
    node("call",BEN,"createIOU",json.dumps([ANA,0,"80000000000000n",5,"Bus fare"])); pg.reload(); pg.wait_for_timeout(3500); go("me",900)   # IOU 5: a friend's BNB IOU, so BNB repay is covered too
    it=pg.locator("[data-iou]").first; ok("Inbox: an IOU made straight on the contract carries no transfer mark, so it reads 'Paid another way' and Accept waits for a tick",it.get_attribute("data-check")=="none" and "Paid another way. Make sure you got the money before you accept." in it.inner_text() and it.get_by_role("button",name="Accept").is_disabled(),it.inner_text()); it.get_by_label("I really owe this.").check()
    pg.get_by_role("button",name="Accept").first.click(); pg.wait_for_timeout(400); ok("accept a friend's BNB IOU",act(ANA)); done()
    node("warp",6*86400); pg.reload(); pg.wait_for_timeout(3500); c=same("three IOUs past due"); ok("the contract says Restricted and the site shows it",c["restricted"] and "Restricted" in main()); api_same(ANA,"while Restricted"); t_api=time.time()
    go("mart"); ok("Restricted: nothing can be taken",all(x.is_disabled() for x in pg.get_by_role("button",name="Take on credit").all()))
    go("me"); n0=pg.get_by_role("button",name="Repay").count(); ok("Restricted: all three overdue IOUs offer Repay",n0==3,n0)
    li=pg.locator("li",has_text="BNB").filter(has=pg.get_by_role("button",name="Repay")).first; li.get_by_role("button",name="Repay").click(); pg.wait_for_timeout(400)
    pr=pg.locator("pre.code").inner_text(); ok("BNB repay prompt carries the exact value",re.search(r"Value: 0\.00008 BNB",pr) is not None,pr[:300]); ok("repay the BNB IOU late",act(ANA)); done()
    c=same("one late repay"); ok("late repay recorded; two still past due, so still Restricted",(c["late"],c["restricted"],c["overdue"])==(1,True,True),c)
    go("me"); pg.get_by_role("button",name="Repay").first.click(); pg.wait_for_timeout(400); ok("late USDT repay, step 1",act(ANA,"step2")); ok("late USDT repay, step 2",act(ANA)); done()
    c=same("two late repays"); ok("one left past due: Restricted is lifted",(c["late"],c["restricted"],c["overdue"])==(2,False,True),c)
    go("me"); pg.get_by_role("button",name="Repay").first.click(); pg.wait_for_timeout(400); ok("last late repay, step 1",act(ANA,"step2")); ok("last late repay, step 2",act(ANA)); done()
    c=same("everything repaid"); ok("no longer overdue, three late marks stay",(c["late"],c["overdue"],c["owedCents"])==(3,False,0),c)
    go("me",1200); t=main(); lab=pg.locator("[aria-label*='IOU Card']").first.get_attribute("aria-label")
    ok("My IOUs: nothing owed, full limit free again","You owe\n0 active" in t and "Available $1.00 of $1 limit" in lab,(t[t.find("You owe"):t.find("You owe")+40],lab))
    ok("History counts every loan with its outcome: 1 on time, 3 late","1 repaid on time, 3 late, 0 declined or cancelled" in t,t[t.find("History"):t.find("History")+140])
    go("mart",1200); t=main(); ok("shop figures: nothing out on loan, 3 shop loans paid back for $0.07","Out on loan now\n0" in t and re.search(r"Loans paid back\s*3\s*\(\$0\.07\)",t) is not None and t.count("100 of 100")==3,t[t.find("Shop wallet"):t.find("Shop wallet")+160])
    go("u-"+ANA,1200); t=main(); ok("my public record lists the same four finished IOUs",t.count("Repaid late")+t.count("Repaid\n")>=4 or len(re.findall(r"Repaid",t))>=4,t[t.find("Promise record"):t.find("Promise record")+200])
    ok("every shop loan came back: the shop holds exactly what it started with, and so do I",int(node("usdt",A["mart"]))==9*10**18 and int(node("usdt",ANA))==100*10**18,(node("usdt",A["mart"]),node("usdt",ANA)))
    # ---- I2. a BNB repayment that could not be delivered waits under my address, and I can collect it
    node("call",ANA,"createIOU",json.dumps([BEN,0,"200000000000000n",7,"Tea"]))   # IOU 6
    node("call",BEN,"acceptIOU",json.dumps(["6n"])); node("block",ANA,"on"); r=node("pay",BEN,"repay",json.dumps(["6"]),"0.0002"); node("block",ANA,"off")
    ok("undelivered BNB is kept under my address on-chain",r=="success" and node("credit",ANA)=="200000000000000",(r,node("credit",ANA)))
    go("me",900); t0=time.time()
    while time.time()-t0<30 and "is waiting for you" not in main(): pg.wait_for_timeout(1000)
    ok("My IOUs shows the waiting BNB with a Collect button","0.0002 BNB is waiting for you" in main(),main()[:400])
    pg.get_by_role("button",name="Collect it").click(); pg.wait_for_timeout(400); pr=pg.locator("pre.code").inner_text(); ok("collect prompt calls withdraw() and sends nothing","withdraw()" in pr and "Value: 0 BNB" in pr,pr[:300])
    ok("collect the waiting BNB",act(ANA)); done(); ok("nothing is left in the contract for me",node("credit",ANA)=="0"); go("me",800); ok("the notice is gone","is waiting for you" not in main())
    # ---- J. leaderboard and other profiles
    go("board"); lis=[li.inner_text() for li in pg.locator("ol.ledger > li").all()]; cb=chain(BEN); ca=chain(ANA)
    def row(name,c): t=next((x for x in lis if name in x),""); return f"Trust {c['score']}, {c['xp']} XP" in t and str(c["score"]*10+c["xp"]) in re.findall(r"\d+",t)
    ok("leaderboard: both members, with the contract's score, XP and points",len(lis)==2 and row("ana",ca) and row("ben",cb),lis)
    ok("leaderboard: higher points first",lis and ("ana" in lis[0])==(ca["score"]*10+ca["xp"]>=cb["score"]*10+cb["xp"]),lis)
    go("u-"+BEN); ok("another member's profile is readable","ben" in main() and "Member No. 000001" in main(),main()[:200])
    ok(f"a confirmed step shows up fast: {sorted(speed)[len(speed)//2]:.1f}s typical, {max(speed):.1f}s slowest of {len(speed)}",max(speed)<8,speed)
    # ---- K. Open Trust: the page and the web API read the same record any lender would
    time.sleep(max(0,31-(time.time()-t_api)))   # past the API's 30-second cache from the Restricted check
    api_same(ANA,"after everything was repaid"); api_same(BEN,"for another member")
    st,h,body=api("/api/trust/"+CAT.lower()); j=json.loads(body); ok("API: an address that never joined reads as not verified, every number 0",st==200 and j["verified"] is False and j["trustScore"]==0 and j["level"]==0 and j["restricted"] is False and j["address"]==CAT,(st,j))
    st,h,body=api("/api/trust/0x123"); ok("API: a wrong address gets status 400 and a JSON error",st==400 and json.loads(body)["error"]=="invalid_address",(st,body[:120]))
    k=next(i for i,ch in enumerate(ANA) if i>1 and ch.isalpha()); typo=ANA[:k]+ANA[k].swapcase()+ANA[k+1:]
    st,h,body=api("/api/trust/"+typo); ok("API: a mixed-case address with a wrong checksum (a typo) gets 400, not 'not verified'",st==400,(st,body[:120]))
    st,h,body=api("/api/trust/"+ANA.lower()); ok("API: an all-lowercase address is accepted",st==200 and json.loads(body)["address"]==ANA,(st,body[:120]))
    st,h,body=api("/api/anything"); ok("API: any other path gets JSON 404, not the website",st==404 and json.loads(body)["error"]=="not_found",(st,body[:120]))
    st,h,body=api("/api/trust/"+ANA,"OPTIONS"); ok("API: browsers on other sites may call it (CORS)",st==204 and h.get("Access-Control-Allow-Origin")=="*",(st,h))
    go("trust",1200); ok("API and code stay folded until asked","/api/trust/" not in main() and pg.get_by_role("button",name="API for developers").get_attribute("aria-expanded")=="false"); pg.get_by_role("button",name="API for developers").click(); pg.wait_for_timeout(400); ok("Open Trust page opens, with the API and the contract read",all(x in main() for x in ("Open Trust","Trust Check for DeFi & CEX","/api/trust/","getUser(address)","never by nickname")),main()[:300])
    held=[]; pg.route(re.compile(r".*127\.0\.0\.1:8547.*"),lambda r: held.append(r))   # hold the chain's answers back
    pg.fill("#tw",ANA); pg.get_by_role("button",name="Check").click(); pg.wait_for_timeout(600); pg.fill("#tw",CAT); pg.wait_for_timeout(200)
    n_held=len(held); free=lambda: [(lambda r: (lambda: r.continue_()))(r) for r in held]
    for f in free():
        try: f()
        except Exception: pass
    held.clear(); pg.unroute(re.compile(r".*127\.0\.0\.1:8547.*"))
    for r in list(held):
        try: r.continue_()
        except Exception: pass
    pg.wait_for_timeout(2500)
    ok("Open Trust: an answer for an address that was changed meanwhile is thrown away",n_held>0 and "Trust Score, out of 100" not in pg.locator("form",has=pg.locator("#tw")).inner_text() and "Record for" not in main() and pg.get_by_role("button",name="Check").is_enabled(),(n_held,main()[main().find("Agentic Wallet address"):][:200]))
    pg.fill("#tw",ANA); pg.get_by_role("button",name="Check").click(); pg.wait_for_timeout(2500); t=main(); c=chain(ANA)
    ok("Open Trust check shows the contract's score, level and flags",str(c["score"]) in t and f"Level {c['level']}, ${c['limitCents']//100} limit" in t and ("Not restricted" in t)==(not c["restricted"]) and ("No overdue IOUs" in t)==(not c["overdue"]) and f"/api/trust/{ANA}" in t and f"Record for {ANA}" in t,t[t.find("Agentic Wallet address"):][:400])
    pg.fill("#tw",CAT); pg.get_by_role("button",name="Check").click(); pg.wait_for_timeout(2500); ok("Open Trust check: a wallet that never joined says so","Not IOU Verified" in main())
    ok("footer links to Open Trust",pg.locator("footer").get_by_role("link",name=re.compile("Open Trust")).count()==1)
    # ---- an address left on a device without its proof (from before proofs existed) is forgotten, and the device is a guest
    c9=b.new_context(viewport={"width":390,"height":844}); p9=c9.new_page(); p9.goto(U+"home"); p9.wait_for_timeout(1200)
    p9.evaluate("m=>localStorage.setItem('agentiou.me',m)",kept[0]); p9.reload(); p9.wait_for_timeout(2500)
    k9=p9.evaluate("Object.keys(localStorage).filter(k=>k.startsWith('agentiou.')).sort()")
    ok("an address kept without a proof is forgotten on the next visit, and the device is a guest","agentiou.me" not in k9 and "agentiou.proof" not in k9 and p9.locator("header").get_by_role("link",name="Get IOU Verified").count()==1,k9)
    p9.evaluate("([m,pr])=>{localStorage.setItem('agentiou.me',m);localStorage.setItem('agentiou.proof',pr)}",kept[:2]); p9.reload(); p9.wait_for_timeout(2500)
    k9=p9.evaluate("Object.keys(localStorage).filter(k=>k.startsWith('agentiou.')).sort()")
    ok("a proof copied to a device without its seal is forgotten too","agentiou.me" not in k9 and "agentiou.proof" not in k9 and p9.locator("header").get_by_role("link",name="Get IOU Verified").count()==1,k9)
    # ---- someone who joined before, on a new device: one small transaction that changes nothing opens the profile there
    p9.evaluate("localStorage.clear()"); p9.goto(U+"start"); p9.wait_for_timeout(1500)
    for _ in range(3): p9.get_by_role("button",name="I did this").first.click(); p9.wait_for_timeout(150)
    p9.fill("#aw",ANA); p9.get_by_role("button",name="Continue").click(); p9.wait_for_timeout(2200); t9=p9.inner_text("main"); pr9=see(p9); before=chain(ANA)
    ok("a member on a new device types nothing but the address: no nickname box, and the prompt keeps the nickname as it is","already IOU Verified as ana" in t9 and p9.locator("#nn").count()==0 and ('Function: setNickname(string), nickname = "ana" (my nickname stays the same)' in pr9 or "Function: checkIn()" in pr9),pr9[:300])
    r=node("sendh",ANA,C_,re.search(r"^Calldata: (0x[0-9a-fA-F]+)$",pr9,re.M).group(1),"legacy"); end=time.time()+22
    while time.time()<end and "agentiou.proof" not in p9.evaluate("Object.keys(localStorage)"): p9.wait_for_timeout(700)
    p9.wait_for_timeout(3500); after=chain(ANA)
    ok("their own transaction opens the profile on the new device, by itself",r.startswith("success") and p9.locator("header").get_by_role("link",name=re.compile("^My profile: ana")).count()==1,(r,p9.locator("header").inner_text()[:120]))
    ok("that transaction changed nothing in the record but what a check-in changes",{k:v for k,v in after.items() if k not in ("xp","checkDays")}=={k:v for k,v in before.items() if k not in ("xp","checkDays")} and after["xp"]-before["xp"] in (0,5,25),(before,after))
    # ---- a device that proved the earlier way, with a signed message, is still that wallet
    p9.evaluate("localStorage.clear()"); dev="ABCD-2345"
    req=json.dumps({"method":"eth_signTypedData_v4","params":[ANA,json.dumps({"domain":{"name":"AgentIOU","version":"1","chainId":56,"verifyingContract":C_},"primaryType":"Proof","types":{"EIP712Domain":[{"name":"name","type":"string"},{"name":"version","type":"string"},{"name":"chainId","type":"uint256"},{"name":"verifyingContract","type":"address"}],"Proof":[{"name":"statement","type":"string"},{"name":"wallet","type":"address"},{"name":"device","type":"string"},{"name":"issued","type":"uint256"},{"name":"expires","type":"uint256"}]},"message":{"statement":"I own this wallet. Show its AgentIOU profile as mine on this device. This signature moves no money and approves nothing.","wallet":ANA,"device":dev,"issued":"1795000000","expires":"1795000900"}})]})
    sg=node("sign",ANA,req); old={"wallet":ANA,"device":dev,"issued":1795000000,"expires":1795000900,"sig":"0x"+re.search(r"([0-9a-fA-F]{128})",sg).group(1)+("1c" if re.search(r"signatureRecovery:\s*01",sg) else "1b")}
    p9.evaluate("([m,pr,d])=>{localStorage.setItem('agentiou.me',m);localStorage.setItem('agentiou.proof',pr);localStorage.setItem('agentiou.device',d)}",[ANA,json.dumps(old),dev]); p9.reload(); p9.wait_for_timeout(4500)
    ok("a proof made the earlier way (a signed message) still opens the profile",p9.locator("header").get_by_role("link",name=re.compile("^My profile: ana")).count()==1 and "agentiou.proof" in p9.evaluate("Object.keys(localStorage)"),p9.locator("header").inner_text()[:120])
    c9.close()
    # ---- a member's own record is read first: the profile shows while the rest of the town is still being read
    hold={"big":False,"held":[]}
    def gate(r):
        try: n=len(json.loads(r.request.post_data or "[]")) if (r.request.post_data or "").lstrip().startswith("[") else 1
        except Exception: n=1
        if hold["big"]: hold["held"].append(r)          # everything after the first round waits
        else:
            if n>=5: hold["big"]=True                    # the first round: the lists, and my own record with them
            r.continue_()
    pg.route(re.compile(r".*127\.0\.0\.1:8547.*"),gate); pg.reload(); pg.wait_for_timeout(3000)
    hdr=pg.locator("header"); early=hdr.get_by_role("link",name="Get IOU Verified").count()==0 and hdr.locator("a[href*='me'],button").count()>0
    ok("on opening, a member's profile shows after the first read, before the other members are read",hold["big"] and len(hold["held"])>0 and early,(hold["big"],len(hold["held"]),hdr.inner_text()[:120]))
    ok("in that moment nothing is kept on the device beyond the address, its proof and its seal",sorted(k for k in keys() if k.startswith("agentiou.") and k not in ("agentiou.ask",))==["agentiou.me","agentiou.proof","agentiou.seal"],keys())
    # while the rest is still on its way, nobody is called "not joined" and no list is called empty
    go("u-"+BEN,500); t=main(); ok("a profile that has not been read yet says it is loading, not that the address has not joined","Loading this profile" in t and "No AgentIOU profile here" not in t,t[:200])
    go("board",500); t=main(); ok("the leaderboard says it is loading instead of showing a short or empty list","Loading the leaderboard" in t and pg.locator("main ol.ledger").count()==0,t[:300])
    go("me",500); t=main(); ok("my own IOU list is not called empty before it has been read","Your IOU list is empty" not in t and "Loading your IOUs" in t or pg.locator("main ul.ledger li").count()>0,t[-300:])
    ok("and before the read, my page shows no counts of nothing: no '0 active', no 'Nothing repaid yet', no '0 repaid on time'","0 active" not in t and "Nothing repaid yet" not in t and "0 repaid on time" not in t,[l for l in t.split("\n") if "active" in l or "repaid" in l][:6])
    go("tasks",500); t=main(); ok("Promise Town does not count 0 members on each level before the members are read","Level 3 · 0" not in t and "Level 1 · 0" not in t,[l for l in t.split("\n") if "Level" in l][:4])
    pg.unroute(re.compile(r".*127\.0\.0\.1:8547.*"))
    for r in hold["held"]:
        try: r.continue_()
        except Exception: pass
    pg.wait_for_timeout(2500); go("board",600); t=main(); ok("once read, the leaderboard lists the members and the loading line is gone","Loading the leaderboard" not in t and pg.locator("main ol.ledger li").count()>=2,t[:300]); go("u-"+BEN,600); ok("and the profile shows",("ben" in main()) and "Loading this profile" not in main()); go("me",600)
    ok("then the full read lands and the page is complete",hdr.get_by_role("link",name="Get IOU Verified").count()==0 and len(pg.evaluate("document.querySelector('main').innerText"))>200)
    # the chain cannot be reached at all: the pages say so instead of "Loading…" for ever
    c3=b.new_context(viewport={"width":390,"height":844}); p3=c3.new_page(); p3.route(re.compile(r".*127\.0\.0\.1:8547.*"),lambda r: r.abort()); p3.goto(U+"board"); t0=time.time(); t3=""
    while time.time()-t0<40:
        p3.wait_for_timeout(500); t3=p3.locator("main").inner_text()
        if "keeps trying" in t3: break
    ok(f"with no chain, the leaderboard says it cannot reach it and no longer says Loading (after {time.time()-t0:.0f}s)","Can't reach BNB Smart Chain yet" in t3 and "Loading the leaderboard" not in t3,t3[:200])
    p3.goto(U+"u-"+BEN); p3.wait_for_timeout(1200); t3=p3.locator("main").inner_text(); ok("and so does a profile","Can't reach BNB Smart Chain yet" in t3 and "Loading this profile" not in t3,t3[:200]); c3.close()
    c2=b.new_context(viewport={"width":390,"height":844}); p2=c2.new_page(); p2.goto(U+"home"); p2.wait_for_timeout(1500)
    p2.evaluate("([m,pr])=>{localStorage.setItem('agentiou.me',m);localStorage.setItem('agentiou.proof',pr);localStorage.setItem('agentiou.seal','0x'+'5a'.repeat(32))}",kept[:2]); p2.reload(); p2.wait_for_timeout(4000)
    ok("the address and its proof copied to another device do not open the profile there",p2.locator("header").get_by_role("link",name="Get IOU Verified").count()==1 and p2.locator("header").get_by_role("link",name=re.compile("^My profile:")).count()==0); c2.close()
    # ---- L. lending from my Agentic Wallet: the transfer is found on the chain, marked on the IOU, and checked again on the friend's own device
    def until(cond,sec=30,page=None):
        end=time.time()+sec
        while time.time()<end:
            try:
                if cond(): return True
            except Exception: pass
            (page or pg).wait_for_timeout(400)
        return False
    def b36(n):
        out=""
        while True:
            out="0123456789abcdefghijklmnopqrstuvwxyz"[n%36]+out; n//=36
            if n==0: return out
    USDT_="0x55d398326f99059fF775485246999027B3197955"
    xfer=lambda to,amt: "0xa9059cbb"+to[2:].lower().rjust(64,"0")+hex(int(round(amt*10**6))*10**12)[2:].rjust(64,"0")
    mark=lambda h: (lambda q: "_t"+b36(int(q[0]))+"."+b36(int(q[1])))(node("pos",h).split())
    def prompt_tx(page,frm):   # send exactly what the prompt on this page says, and answer with the status and the transaction's hash
        pr=page.locator("pre.code").inner_text(); data=re.search(r"^Calldata: (0x[0-9a-fA-F]+)$",pr,re.M)
        if data: return node("sendv",frm,re.search(r"Call contract (0x[0-9a-fA-F]{40})",pr).group(1),data.group(1),re.search(r"Value: ([\d.]+) BNB",pr).group(1)).split()
        m=re.search(r"Send exactly ([\d.]+) BNB to (0x[0-9a-fA-F]{40})",pr); return node("sendv",frm,m.group(2),"0x",m.group(1)).split()
    def start_wallet(to,amount,note):
        if pg.locator("[data-kind]").count(): pg.get_by_role("button",name="Change").click(); pg.wait_for_timeout(300)
        pg.locator("main [data-kinds]").get_by_role("button",name="From my Agentic Wallet",exact=True).click(); pg.wait_for_timeout(600)
        pg.fill("#to",to); pg.fill("#am",amount); pg.fill("#me",note); pg.wait_for_timeout(700)
    tr=pg.locator("[data-transfer]"); st=lambda: tr.get_attribute("data-transfer"); wr=pg.get_by_role("button",name="Write the prompt for my agent"); chk=tr.get_by_role("button",name=re.compile("^Check"))
    def paste(h):
        if pg.locator("#tx").count()==0: tr.get_by_role("button",name="Paste the transaction ID").click(); pg.wait_for_timeout(200)
        pg.fill("#tx",h); chk.click(); until(lambda: st()=="found" or chk.inner_text()=="Check this transaction",25); pg.wait_for_timeout(300); return tr.inner_text()
    go("me",900); n0=int(node("count")); ben0=int(node("usdt",BEN))
    pg.get_by_role("button",name="Send an IOU to a friend").click(); pg.wait_for_timeout(400); pg.locator("[data-send-sheet]").get_by_role("button",name="From my Agentic Wallet",exact=True).click(); pg.wait_for_timeout(600)
    pg.fill("#to",BEN); pg.fill("#am","0.3"); pg.fill("#me","Bus card"); pg.wait_for_timeout(700)
    ok("wallet: Send and 'I already sent it' appear once the boxes are right, and the IOU waits",st()=="idle" and tr.get_by_role("button",name="Send 0.3 USDT").count()==1 and tr.get_by_role("button",name="I already sent it").count()==1 and wr.is_disabled(),tr.inner_text())
    tr.get_by_role("button",name="I already sent it").click(); ok("wallet: nothing was sent, so the look at the chain finds nothing and asks for the transaction ID",until(lambda: st()=="ask") and pg.locator("#tx").count()==1,tr.inner_text())
    t=paste("0x"+"12"*32); ok("wallet, pasted ID: one the chain does not have is refused","does not have that transaction yet" in t and st()!="found",t[-220:])
    h=node("sendh",BEN,USDT_,xfer(CAT,0.3)).split()[-1]; t=paste(h); ok("wallet, pasted ID: someone else's transfer is refused","not from your Agentic Wallet" in t and st()!="found",t[-220:])
    h_cat=node("sendh",ANA,USDT_,xfer(CAT,0.3)).split()[-1]; t=paste(h_cat); ok("wallet, pasted ID: my own transfer to another address is refused","went to a different address" in t and st()!="found",t[-220:])
    r=node("sendh",ANA,USDT_,xfer(BEN,5000)).split(); t=paste(r[-1]); ok("wallet, pasted ID: a transfer that failed on the chain is refused",r[0]=="reverted" and "failed, so no money moved" in t and st()!="found",(r[0],t[-220:]))
    h=node("sendh",ANA,USDT_,"0x095ea7b3"+C_[2:].lower().rjust(64,"0")+"0"*64).split()[-1]; t=paste(h); ok("wallet, pasted ID: a transaction that is not a transfer is refused","not a plain transfer" in t and st()!="found",t[-220:])
    ok("wallet: none of that moved a cent to ben, and no IOU was written",int(node("usdt",BEN))==ben0-3*10**17 and int(node("count"))==n0 and wr.is_disabled(),(int(node("usdt",BEN))-ben0,int(node("count"))-n0)); ben0=int(node("usdt",BEN))   # ben's own 0.3 to cat, above, is the only thing that left his wallet
    tr.get_by_role("button",name="Send 0.3 USDT").click(); pg.wait_for_timeout(600); pr=pg.locator("pre.code").inner_text()
    ok("wallet: the Send prompt is a plain transfer of exactly 0.3 USDT to ben, on the token itself, with no approval","Call contract "+USDT_ in pr and "transfer(address,uint256)" in pr and "Calldata: "+xfer(BEN,0.3) in pr and "Value: 0 BNB" in pr and "approve(" not in pr and "Do not execute until I confirm" in pr,pr)
    r=prompt_tx(pg,ANA); h_ok=r[-1]; ok("wallet: after Send, the site finds the transfer on the chain by itself",r[0]=="success" and confirm(),r); ok("wallet: the sheet says so","Found your transfer. Now write the IOU." in pg.locator("[role=dialog]").inner_text()); done()
    ok("wallet: the money went straight from my wallet to ben's, exactly 0.3 USDT",int(node("usdt",BEN))-ben0==3*10**17,int(node("usdt",BEN))-ben0)
    ok("wallet: the page shows the transfer it found, and the IOU can now be written",st()=="found" and "Found your transfer: 0.3 USDT to ben" in tr.inner_text() and wr.is_enabled(),tr.inner_text())
    wr.click(); until(lambda: pg.locator("pre.code").count()==1,15); pr=pg.locator("pre.code").inner_text(); mk=mark(h_ok)
    ok("wallet: the IOU prompt ends the note with the place of that very transfer on the chain",f'memo = "Bus card {mk}"' in pr and "createIOU(" in pr and "moves no money" in pr,(mk,pr[:420]))
    ok("wallet: send the IOU",act(ANA)); done(); idA=int(node("count")); x=json.loads(node("iou",idA))
    ok("wallet: once the IOU is written, that transfer is no longer attached to the form",until(lambda: st()=="idle",15) and f"now marked on IOU No. {idA}" in tr.inner_text() and wr.is_disabled(),tr.inner_text())
    ok("wallet: on the chain the IOU names ben and 0.3 USDT, is waiting for him, and its note carries the mark",idA==n0+1 and x["creditor"]==ANA and x["debtor"]==BEN and x["amount"]==str(3*10**17) and x["memo"]=="Bus card "+mk and x["status"]==0,x)
    go("me",900); row=pg.locator("li:has(> div.line)",has_text="Bus card"); ok("wallet: my list shows the note without the mark",row.count()==1 and "_t" not in row.inner_text(),row.inner_text() if row.count() else main()[-300:])
    row.get_by_role("button",name="Details").click(); pg.wait_for_timeout(200); ok("wallet: its details say it was paid from an Agentic Wallet","From an Agentic Wallet. The transfer is marked on this IOU." in row.inner_text(),row.inner_text()[-200:])
    # the same transfer cannot back a second IOU
    go("new",700); start_wallet(BEN,"0.3","Again")
    ok("wallet: a transfer already marked on an IOU is not offered again",st()=="idle" and wr.is_disabled(),tr.inner_text())
    tr.get_by_role("button",name="I already sent it").click(); a1=until(lambda: st()=="ask"); t=paste(h_ok)
    ok("wallet: the look does not take it either, and its transaction ID is refused with that IOU's number",a1 and st()=="ask" and f"already used in IOU No. {idA}" in t and wr.is_disabled(),t[-220:])
    # BNB works the same way: a plain transfer with a value and no data
    pg.locator("fieldset label",has_text="BNB").click(); pg.fill("#am","0.0002"); pg.fill("#me","Tea money"); pg.wait_for_timeout(700); bnb0=int(node("bnb",BEN))
    tr.get_by_role("button",name="Send 0.0002 BNB").click(); pg.wait_for_timeout(600); pr=pg.locator("pre.code").inner_text()
    ok("wallet, BNB: the Send prompt is a plain transfer of the exact value, with no contract call",f"Send exactly 0.0002 BNB to {BEN} (ben)" in pr and "Value: 0.0002 BNB" in pr and "Calldata" not in pr and "Do not execute until I confirm" in pr,pr)
    r=prompt_tx(pg,ANA); h_bnb=r[-1]; ok("wallet, BNB: the site finds the plain BNB transfer by itself",r[0]=="success" and confirm(),r); done()
    ok("wallet, BNB: ben received exactly that",int(node("bnb",BEN))-bnb0==2*10**14,int(node("bnb",BEN))-bnb0)
    wr.click(); until(lambda: pg.locator("pre.code").count()==1,15); pr=pg.locator("pre.code").inner_text()
    ok("wallet, BNB: the IOU is in BNB for the same amount, with that transfer's mark","asset = BNB" in pr and "amount = 0.0002 BNB" in pr and f'memo = "Tea money {mark(h_bnb)}"' in pr,pr[:420]); ok("wallet, BNB: send the IOU",act(ANA)); done(); idB=int(node("count"))
    # IOUs made straight on the contract, around the site: none of them can show as checked on the friend's device
    h2=node("sendh",ANA,USDT_,xfer(BEN,0.3)).split()[-1]   # a real, unused transfer of 0.3 from me to ben
    mk_n=lambda memo,amount: (node("call",ANA,"createIOU",json.dumps([BEN,1,str(amount)+"n",5,memo])), int(node("count")))[1]
    idN=mk_n("Snack",10**17)                         # no mark at all
    idU=mk_n("Twice "+mk,3*10**17)                   # the mark of a transfer an earlier IOU already used
    idO=mk_n("Other "+mark(h_cat),3*10**17)          # a real transfer of mine, but to someone else
    idX=mk_n("Nowhere _t1.2s",3*10**17)              # a place on the chain that holds no such transaction
    idL=mk_n("Less "+mark(h2),2*10**17)              # a real transfer to ben, but of a different amount than the IOU
    node("call",BEN,"createIOU",json.dumps([ANA,1,str(10**17)+"n",5,"Old debt"])); idD=int(node("count")); node("call",ANA,"acceptIOU",json.dumps([f"{idD}n"]))
    node("sendh",ANA,USDT_,"0x095ea7b3"+C_[2:].lower().rjust(64,"0")+hex(10**17)[2:].rjust(64,"0")); h_rep=node("callh",ANA,"repay",json.dumps([f"{idD}n"])).split()
    idR=mk_n("Repay "+mark(h_rep[-1]),10**17)        # my own repayment to ben through the contract, dressed up as a loan
    ok("the stand-in IOUs for the next checks are on the chain",h_rep[0]=="success" and [json.loads(node("iou",i))["status"] for i in (idN,idU,idO,idX,idL,idR)]==[0]*6,(h_rep,idN,idR))
    cB=b.new_context(viewport={"width":390,"height":844}); pB=cB.new_page(); eB=[]; pB.on("pageerror",lambda e: eB.append(str(e)[:200])); pB.on("console",lambda m: m.type=="error" and "Failed to load resource" not in m.text and "ERR_FAILED" not in m.text and eB.append(m.text[:200]))
    def prove(page,who):   # a member opens their profile on a new device: one small transaction from their own wallet
        page.goto(U+"start"); page.wait_for_timeout(2500)
        for _ in range(3): page.get_by_role("button",name="I did this").first.click(); page.wait_for_timeout(150)
        page.fill("#aw",who); page.get_by_role("button",name="Continue").click(); page.wait_for_timeout(2200)
        node("sendh",who,C_,re.search(r"^Calldata: (0x[0-9a-fA-F]+)$",see(page),re.M).group(1))
        return until(lambda: "agentiou.proof" in page.evaluate("Object.keys(localStorage)"),25,page)
    ok("ben opens his profile on his own device",prove(pB,BEN)); pB.wait_for_timeout(3500); pB.evaluate("location.hash='me'"); pB.wait_for_timeout(1500)
    item=lambda i: pB.locator(f"[data-iou='{i}']"); chk_of=lambda i: item(i).get_attribute("data-check")
    until(lambda: all(chk_of(i) not in (None,"checking") for i in (idA,idB,idN,idU,idO,idX,idL,idR)),45,pB)
    ok("friend's device: the Inbox reads the marked transfer from the chain itself and shows it as checked, with no tick needed",chk_of(idA)=="ok" and "Checked: 0.3 USDT from ana reached your Agentic Wallet." in item(idA).inner_text() and item(idA).locator("input[type=checkbox]").count()==0 and item(idA).get_by_role("button",name="Accept").is_enabled(),item(idA).inner_text() if item(idA).count() else pB.inner_text("main")[:300])
    ok("friend's device: the BNB one is checked the same way",chk_of(idB)=="ok" and "Checked: 0.0002 BNB from ana reached your Agentic Wallet." in item(idB).inner_text(),item(idB).inner_text() if item(idB).count() else "")
    ok("friend's device: an IOU with no mark reads 'Paid another way', and Accept waits for a tick",chk_of(idN)=="none" and "Paid another way. Make sure you got the money before you accept." in item(idN).inner_text() and item(idN).get_by_role("button",name="Accept").is_disabled(),item(idN).inner_text() if item(idN).count() else "")
    for i,why in ((idU,"the mark of a transfer that an earlier IOU already used"),(idO,"a real transfer that went to someone else"),(idX,"a place on the chain that holds no such transaction"),(idL,"a real transfer of a different amount"),(idR,"a repayment through the contract, dressed up as a loan")):
        ok(f"friend's device: {why} does not show as checked",chk_of(i)=="bad" and "No transfer found for this IOU. Accept only if you really owe it." in item(i).inner_text() and "Checked" not in item(i).inner_text() and item(i).get_by_role("button",name="Accept").is_disabled(),(chk_of(i),item(i).inner_text()[:200] if item(i).count() else ""))
    item(idU).get_by_label("I really owe this.").check(); ok("friend's device: the tick is what turns Accept on for an unchecked IOU",item(idU).get_by_role("button",name="Accept").is_enabled()); item(idU).get_by_label("I really owe this.").uncheck()
    # the chain does not answer the question about that one transaction: the Inbox says so, lets ben decide, and keeps asking
    pB.evaluate("Object.keys(localStorage).filter(k=>k.startsWith('agentiou.ok.')).forEach(k=>localStorage.removeItem(k))")
    def gate2(r):
        try: r.abort() if "eth_getTransactionByBlockNumberAndIndex" in (r.request.post_data or "") else r.continue_()
        except Exception: pass   # the page moved on while the request was held
    pB.route(re.compile(r".*127\.0\.0\.1:8547.*"),gate2); pB.reload(); pB.wait_for_timeout(3500); pB.evaluate("location.hash='me'"); pB.wait_for_timeout(1500)
    ok("friend's device: when the chain does not answer, the Inbox says it cannot check and asks for the tick instead",until(lambda: chk_of(idB)=="down",40,pB) and "Can't check the transfer right now. Look in your Agentic Wallet before you accept." in item(idB).inner_text() and item(idB).get_by_role("button",name="Accept").is_disabled() and item(idB).get_by_label("I really owe this.").count()==1,item(idB).inner_text() if item(idB).count() else "no item")
    pB.unroute(re.compile(r".*127\.0\.0\.1:8547.*")); ok("friend's device: it keeps asking, and shows the transfer as checked once the chain answers",until(lambda: chk_of(idB)=="ok" and chk_of(idA)=="ok",40,pB) and "Checked: 0.0002 BNB from ana" in item(idB).inner_text(),(chk_of(idA),chk_of(idB)))
    item(idA).get_by_role("button",name="Accept").click(); pB.wait_for_timeout(600); rB=prompt_tx(pB,BEN); pB.get_by_role("button",name="I confirmed in my agent").click()
    ok("friend accepts the checked IOU from his own device, and it is active on the chain",rB[0]=="success" and until(lambda: pB.locator("[role=dialog]").get_by_role("button",name="Done").count()==1,30,pB) and json.loads(node("iou",idA))["status"]==1,rB); pB.get_by_role("button",name="Done").click()
    # a transfer older than a day cannot start a new IOU, on either side
    h_old=node("sendh",ANA,USDT_,xfer(BEN,0.1)).split()[-1]; mk_old=mark(h_old); node("warp",25*3600)
    pg.reload(); pg.wait_for_timeout(3500); go("new",800); start_wallet(BEN,"0.1","Late")
    tr.get_by_role("button",name="I already sent it").click(); a1=until(lambda: st()=="ask"); t=paste(h_old)
    ok("wallet: a transfer older than 24 hours is not taken, by the look or by its transaction ID",a1 and st()=="ask" and "older than 24 hours" in t and wr.is_disabled(),t[-220:])
    idS=mk_n("Stale "+mk_old,10**17); pB.reload(); pB.wait_for_timeout(3500); pB.evaluate("location.hash='me'"); pB.wait_for_timeout(1500); until(lambda: chk_of(idS) not in (None,"checking"),40,pB)
    ok("friend's device: an IOU that marks a transfer made more than a day before it does not show as checked",chk_of(idS)=="bad" and item(idS).get_by_role("button",name="Accept").is_disabled(),(chk_of(idS),item(idS).inner_text()[:160] if item(idS).count() else ""))
    ok("friend's device: checking transfers keeps nothing new on the device",sorted(k for k in pB.evaluate("Object.keys(localStorage)") if k.startswith("agentiou.") and k not in ("agentiou.ask","agentiou.sound","agentiou.reduce"))==["agentiou.me","agentiou.proof","agentiou.seal"],pB.evaluate("Object.keys(localStorage)"))
    ok("my device: lending from the wallet keeps nothing new on the device either",sorted(k for k in keys() if k.startswith("agentiou.") and k not in ("agentiou.ask",))==["agentiou.me","agentiou.proof","agentiou.seal"],keys())
    ok("friend's device: no script errors",not eB,eB[:3]); cB.close()
    ok("the page only ever talked to its own host and the chain",hosts<={"127.0.0.1:4175","127.0.0.1:8547"},hosts); ok("no script errors",not errs,errs[:3]); b.close()
finally:
    srv.terminate(); anvil.terminate()
    import os, signal as _sg
    try: os.killpg(wr.pid,_sg.SIGTERM)
    except Exception: pass
print(f"\n{sum(res)} of {len(res)} live checks passed")
