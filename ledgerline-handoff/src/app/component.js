/* Ledgerline — screen logic and sample data. Extracted verbatim from the approved design.
   Replace the sample data (FILES, BANK, recs) with the /state payload; see docs/INTEGRATION.md. */
const FILES=[['bank-statement.pdf','Bank statement','11 transactions','ok','ready'],['receipt-cash.pdf','Receipt','Cash payment','ok','ready'],['receipt-itemized.pdf','Receipt','3 line items','ok','ready'],['receipt-tip.pdf','Receipt','Tip included','ok','match'],['receipt-photo.png','Photo receipt','Total unreadable','warn','tea'],['invoice-discount.pdf','Invoice','Early-payment discount','ok','done'],['invoice-partial.pdf','Invoice','Partly paid, date unclear','warn','wick'],['email-receipt.eml','Forwarded email','Receipt, no currency','warn','tansy'],['email-receipt-rendered.pdf','Email printout','Receipt, no currency','warn','tansy'],['marketing-letter.pdf','Letter','No financial content','none',null],['corrupt-source.pdf','Unknown','Couldn’t be read','err','failed']];
const BANK=[['r1','Sep 02','BRAMBLEFERN STUDIO SUPPLIES',-62.40,'Bramblefern Studio supplies'],['r2','Sep 03','INCOMING PMT DAPPLEFEN GUILD',1200,'Dapplefen Guild'],['r3','Sep 05','MONTHLY ACCOUNT MAINTENANCE',-15,'Monthly account maintenance'],['r4','Sep 08','CALDERMOSS WORKSHOP SUPPLIES',-128.75,'Caldermoss Workshop supplies'],['r5','Sep 11','LOOMVETCH PRINTWORKS',-243.30,'Loomvetch Printworks'],['r6','Sep 12','INCOMING PMT INKLEFEN GUILD',480,'Inklefen Guild'],['r7','Sep 14','INCOMING PMT UMBERQUILL COOP',310,'Umberquill Cooperative'],['r8','Sep 16','COPPICESPUN BISTRO #2291',-36.20,'Coppicespun Bistro'],['r9','Sep 18','BRIARVETCH LOCKER RENTAL',-45,'Briarvetch Locker rental'],['r10','Sep 22','NIGHTJARFOLD STUDIO POSTAGE',-22.85,'Nightjarfold Studio postage'],['r11','Sep 25','MORROWQUARTZ GUILD SUPPLIES',-87.10,'Morrowquartz Guild supplies']];
const READY_IDS=['r1','r2','r3','r4','r6','r7','r9','r10','r11','cash','itemized'];
const f2=(n)=>Math.abs(n).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
const usd=(n)=>(n<0?'−':'')+'$'+f2(n);
const sg=(n)=>(n<0?'−':'+')+f2(n);
const KIND={observed:['Read from document','k-o'],derived:['Calculated','k-d'],ambiguous:['Two readings','k-a'],unreadable:['Unreadable','k-u'],absent:['Not on document','k-n'],declared:['Declared','k-s'],corrected:['Corrected by you','k-c'],inherited:['From statement','k-i']};
const VC={derived:'v-d',ambiguous:'v-a',unreadable:'v-u',declared:'v-s',corrected:'v-c',absent:'v-n'};
const NAMES={match:'Coppicespun Bistro',tea:'Marshspindle Tea Stall',wick:'Wickspindle Displays',tansy:'Tansyglass Market',ready:'Clean records'};
class Component extends DCLogic {
  constructor(p){super(p);this.state={screen:'home',proc:0,sel:'match',nav:'review',hov:null,approved:{r5:1,loom:1},dec:'open',date:null,teaMode:null,fixing:false,teaFix:'',teaWhy:'Read from a clearer copy',tansy:false,rs:{},excl:{},open:{},legend:false,exp:false,expStage:0,expCsv:true,expJson:true,toast:null,
    hist:[{t:'Earlier today',who:'Maya R.',text:'Approved bank line Sep 11 · Loomvetch Printworks (−$243.30)'},{t:'Earlier today',who:'Maya R.',text:'Approved invoice-discount.pdf · Loomvetch Printworks'},{t:'Earlier today',who:'Maya R.',text:'Confirmed match: Loomvetch Printworks invoice ↔ bank line Sep 11. Counted once.'}]};}
  componentWillUnmount(){clearInterval(this._t);clearTimeout(this._x);clearTimeout(this._y);}
  toast(m){this.setState({toast:m});clearTimeout(this._x);this._x=setTimeout(()=>this.setState({toast:null}),2600);}
  ev(text,x){return Object.assign({t:'Just now',who:'Maya R.',text},x||{});}
  addH(h,text,x){return [this.ev(text,x)].concat(h);}
  start=()=>{this.setState({screen:'proc',proc:0});clearInterval(this._t);this._t=setInterval(()=>{if(this.state.proc>=13){clearInterval(this._t);return;}this.setState({proc:this.state.proc+1});},380);};
  renderVals(){
    const s=this.state,set=(o)=>this.setState(o);
    const ap=s.approved,dec=s.dec;
    const st={
      match:ap.tip?'approved':(dec==='confirmed'||dec==='separate')?'approve':'decide',
      tea:ap.tea?'approved':s.teaMode?'approve':'decide',
      wick:ap.wick?'approved':s.date?'approve':'decide',
      tansy:ap.tansy1?'approved':s.tansy?'approve':'decide'};
    const ORDER=['match','tea','wick','tansy'];
    const decLeft=ORDER.filter(k=>st[k]==='decide').length;
    const readyLeft=READY_IDS.filter(k=>!ap[k]);
    const apprCount=Object.keys(ap).length;
    const sel=s.sel;
    const why={match:'Possible same payment · blocks approval',tea:'Total unreadable · recovered from math',wick:'Date reads two ways · partly paid',tansy:'Currency not printed · 2 receipts'};
    const mk=(k)=>({name:NAMES[k],why:st[k]==='approve'?{match:(dec==='confirmed'?'Matched · ':'Kept separate · ')+'approve both rows',tea:'Provisional total accepted',wick:'Date chosen',tansy:'USD declared'}[k]:why[k],pick:()=>set({sel:k,nav:'review',hov:null}),cls:'qi'+(sel===k?' on':''),dot:'#B7791F'});
    const decideItems=ORDER.filter(k=>st[k]==='decide').map(mk);
    const approveItems=ORDER.filter(k=>st[k]==='approve').map(mk);
    if(readyLeft.length)approveItems.push({name:readyLeft.length+' clean records',why:'Nothing unusual found · approve together',pick:()=>set({sel:'ready',nav:'review',hov:null}),cls:'qi'+(sel==='ready'?' on':'')});
    const approvedItems=ORDER.filter(k=>st[k]==='approved').map(k=>Object.assign(mk(k),{why:''}));
    const pickFailed=()=>set({sel:'failed',nav:'review',hov:null});
    const nextKey=()=>{const d=ORDER.find(k=>st[k]==='decide');if(d)return d;const a=ORDER.find(k=>st[k]==='approve');if(a)return a;if(readyLeft.length)return 'ready';return null;};
    const cont=()=>{const k=nextKey();if(k)set({sel:k,nav:'review',hov:null});else set({exp:true,expStage:0});};
    const pendingApprove=ORDER.filter(k=>st[k]==='approve').length+(readyLeft.length?1:0);
    let headline,subline,contLabel;
    if(decLeft>0){headline=decLeft+(decLeft===1?' decision left':' decisions left');subline='Then approve and export.';contLabel='Continue: '+NAMES[nextKey()]+' →';}
    else if(pendingApprove>0){headline='Ready to approve';subline='All questions answered.';contLabel='Continue →';}
    else{headline='All 19 approved';subline='Nothing left to review.';contLabel='Export →';}
    const nav=(k)=>'nv'+(s.nav===k?' on':'');
    // ---- records ----
    const bankName=(id)=>BANK.find(b=>b[0]===id);
    const recs=[];
    let bal=8420.15;const balOf={};BANK.forEach(b=>{bal=Math.round((bal+b[3])*100)/100;balOf[b[0]]=bal;});
    const linkCpb=dec==='confirmed'?'confirmed':dec==='separate'?'rejected':'proposed';
    BANK.forEach(b=>recs.push({id:b[0],day:+b[1].slice(4),date:b[1],name:b[4],type:'bank_line',file:'bank-statement.pdf',amt:b[3],origin:'observed',link:b[0]==='r5'?'confirmed':b[0]==='r8'?linkCpb:'none'}));
    recs.push({id:'loom',day:6,date:'Sep 06',name:'Loomvetch Printworks',type:'invoice',file:'invoice-discount.pdf',amt:-243.30,origin:'observed',link:'confirmed',inv:true});
    recs.push({id:'cash',day:9,date:'Sep 09',name:'Wrenflax Bread Shop',type:'receipt',file:'receipt-cash.pdf',amt:-14.75,origin:'observed',link:'none'});
    recs.push({id:'itemized',day:10,date:'Sep 10',name:'Mossquill Paper Goods',type:'receipt',file:'receipt-itemized.pdf',amt:-58.32,origin:'observed',link:'none'});
    recs.push({id:'wick',day:s.date==='oct'?99:10,date:s.date==='oct'?'Oct 09':s.date==='sep'?'Sep 10':'Date?',name:'Wickspindle Displays',type:'invoice',file:'invoice-partial.pdf',amt:-1260,origin:s.date?'corrected':'observed',link:'none',inv:true});
    const teaAmt=s.teaMode==='corrected'?-(parseFloat(s.teaFix)||0):-12.34;
    recs.push({id:'tea',day:13,date:'Sep 13',name:'Marshspindle Tea Stall',type:'receipt',file:'receipt-photo.png',amt:teaAmt,origin:s.teaMode==='corrected'?'corrected':'derived',link:'none'});
    recs.push({id:'tip',day:15,date:'Sep 15',name:'Coppicespun Bistro',type:'receipt',file:'receipt-tip.pdf',amt:-36.20,origin:'observed',link:linkCpb});
    recs.push({id:'tansy1',day:19,date:'Sep 19',name:'Tansyglass Market',type:'receipt',file:'email-receipt.eml',amt:-41.18,origin:s.tansy?'declared':'observed',link:'none'});
    recs.push({id:'tansy2',day:24,date:'Sep 24',name:'Tansyglass Market',type:'receipt',file:'email-receipt-rendered.pdf',amt:-27.60,origin:s.tansy?'declared':'observed',link:'none'});
    recs.sort((a,b)=>a.day-b.day);
    // ---- worksheet rows ----
    const rowsOut=[];
    const stText=(ids)=>ids.every(i=>ap[i])?['Approved','ok']:null;
    recs.forEach(r=>{
      if(r.id==='loom')return;
      if(r.id==='r5'){const kids=s.open.loom;rowsOut.push({date:'Sep 11',name:'Loomvetch Printworks',kind:'Invoice paid by bank line · counted once',file:'invoice-discount.pdf + bank',amt:-243.30,status:'Approved',scls:'ok',canToggle:true,toggle:()=>set({open:Object.assign({},s.open,{loom:!s.open.loom})}),toggleText:kids?'Hide sources':'Show sources',pad:0});
        if(kids){rowsOut.push({date:'Sep 06',name:'Invoice',kind:'Obligation · source row kept',file:'invoice-discount.pdf',amt:null,amtText:'$243.30 due',status:'Source',scls:'m3',pad:14,sub:true},{date:'Sep 11',name:'Bank line',kind:'Payment · source row kept',file:'bank-statement.pdf',amt:null,amtText:'−$243.30',status:'Source',scls:'m3',pad:14,sub:true});}return;}
      if(r.id==='tip'&&dec==='confirmed'){return;}
      if(r.id==='r8'&&dec==='confirmed'){const kids=s.open.cpb;rowsOut.push({date:'Sep 16',name:'Coppicespun Bistro',kind:'Receipt matched to bank line · counted once',file:'receipt-tip.pdf + bank',amt:-36.20,status:ap.r8?'Approved':'Needs approval',scls:ap.r8?'ok':'m2',canToggle:true,toggle:()=>set({open:Object.assign({},s.open,{cpb:!s.open.cpb})}),toggleText:kids?'Hide sources':'Show sources',pad:0});
        if(kids){rowsOut.push({date:'Sep 15',name:'Receipt',kind:'Source row kept',file:'receipt-tip.pdf',amtText:'−$36.20',amt:null,status:'Source',scls:'m3',pad:14,sub:true},{date:'Sep 16',name:'Bank line',kind:'Source row kept',file:'bank-statement.pdf',amtText:'−$36.20',amt:null,status:'Source',scls:'m3',pad:14,sub:true});}return;}
      let status='Not reviewed',scls='m3';
      if(ap[r.id]){status='Approved'+(r.origin==='derived'?' · derived total':r.origin==='corrected'?' · corrected':r.origin==='declared'?' · USD declared':'');scls='ok';}
      else if(r.id==='r8'||r.id==='tip'){status=dec==='separate'?'Ready to approve':'Waiting on match';scls=dec==='separate'?'m2':'wn';}
      else if(r.id==='tea'){status=s.teaMode?'Ready · '+(s.teaMode==='corrected'?'corrected':'derived total'):'Total unconfirmed';scls=s.teaMode?'m2':'wn';}
      else if(r.id==='wick'){status=s.date?'Ready to approve':'Date unconfirmed';scls=s.date?'m2':'wn';}
      else if(r.id==='tansy1'||r.id==='tansy2'){status=s.tansy?'Ready · USD declared':'Currency not printed';scls=s.tansy?'m2':'wn';}
      else if(READY_IDS.indexOf(r.id)>=0){status='Looks clean';scls='m2';}
      const kind=r.type==='bank_line'?'Bank line':r.type==='invoice'?'Invoice · obligation':'Receipt · payment record';
      rowsOut.push({date:r.date,name:r.name,kind,file:r.file,amt:r.inv?null:r.amt,amtText:r.inv?'$'+f2(r.amt)+' due':null,status,scls,pad:0,orderKey:r.day});
    });
    const wsRows=rowsOut.map(r=>({date:r.date,name:r.name,kind:r.kind,file:r.file,amt:r.amtText||usd(r.amt),acls:r.amtText?'m3':(r.amt>0?'ok':''),status:r.status,scls:r.scls,canToggle:!!r.canToggle,toggle:r.toggle||(()=>{}),toggleText:r.toggleText||'',pad:r.pad+'px',bg:r.sub?'#FAF9F5':'transparent'}));
    let out=0,inn=0;rowsOut.forEach(r=>{if(r.amt==null)return;if(r.amt<0)out+=-r.amt;else inn+=r.amt;});
    const sheetWarn=(dec==='open'||dec==='unresolved');
    // ---- panel model ----
    const isDecision=s.nav==='review'&&sel==='match';
    const isPane=s.nav==='review'&&sel!=='match';
    const hov=s.hov;
    const F=(label,value,kind,x)=>{const k=KIND[kind];x=x||{};return {label,value,vcls:VC[kind]||'',kind:k[0],kcls:k[1],note:x.note||'',enter:()=>set({hov:x.hl||null}),leave:()=>set({hov:null})};};
    const L=(t,a,f,x)=>({t,a:a||'',cls:(hov&&hov===f?'hl ':'')+((x&&x.sm)?'sm':'')});
    let pType='',pTitle='',pLead='',fields=[],checks=[],docName='',docMeta='',dStmt=false,dRc=false,dInv=false,dFail=false,dMail=false,rcLines=[],rcWrapStyle='',rcPaperStyle='padding:22px 22px 20px;font-size:12px;line-height:1.55;color:#25282C',techLine='',changeLine='None yet.';
    let invDate='09/10/2026',invDateCls='',invDueCls='';
    if(sel==='tea'){
      pType='Receipt · photo';pTitle='Marshspindle Tea Stall';pLead='The printed total is smudged. The subtotal and tax are clear, so a provisional total can be calculated.';
      docName='receipt-photo.png';docMeta='Photo · 1 page';dRc=true;
      rcWrapStyle='background:#C9C2B3;padding:26px 22px;border-radius:6px;transform:rotate(-1.4deg)';rcPaperStyle='padding:20px 20px 18px;font-size:12px;line-height:1.6;color:#2b2b2b;filter:contrast(.95) brightness(.98)';
      rcLines=[L('MARSHSPINDLE TEA STALL'),L('Stall 14 · Riverside Mkt'),L('09/13/26  11:52'),L(' '),L('Jasmine pearl 100g','7.20'),L('Tea strainer','4.20'),L(' '),L('SUBTOTAL','11.40','subtotal'),L('SALES TAX 8.25%','0.94','tax'),L('TOTAL','','total',{sm:1}),L(' '),L('CASH')];
      const accepted=s.teaMode==='accepted',corr=s.teaMode==='corrected';
      fields=[F('Merchant','Marshspindle Tea Stall','observed',{hl:null}),F('Date','Sep 13, 2026','observed'),F('Subtotal','$11.40','observed',{hl:'subtotal'}),F('Tax','$0.94','observed',{hl:'tax'}),
        corr?F('Total','$'+f2(parseFloat(s.teaFix)||0),'corrected',{hl:'total',note:'was unreadable · '+s.teaWhy}):F('Total','$12.34','derived',{hl:'total',note:accepted?'accepted as provisional':'subtotal + tax'}),
        F('Currency','USD','declared',{note:'batch setting'}),F('Payment','Cash','observed')];
      checks=[{g:'✓',cls:'ok',t:'Subtotal $11.40 + tax $0.94 = $12.34'},{g:'!',cls:'er',t:'Printed total could not be read'},{g:'!',cls:'wn',t:'No bank line to cross-check this amount against'}];
      techLine='record r1 · source receipt-photo.png · rule subtotal_plus_tax · route exception · total.kind derived';
      changeLine=corr?'Total entered by you ($'+f2(parseFloat(s.teaFix)||0)+', '+s.teaWhy.toLowerCase()+').':accepted?'Calculated total accepted as provisional.':'None yet.';
    } else if(sel==='wick'){
      pType='Invoice · obligation';pTitle='Wickspindle Displays';pLead='Invoice INV-2207 for $1,860.00. Part is paid, and the date reads two ways.';
      docName='invoice-partial.pdf';docMeta='PDF · 1 page';dInv=true;
      invDate=s.date==='sep'?'Sep 10, 2026':s.date==='oct'?'Oct 9, 2026':'09/10/2026';invDateCls=(hov==='date'?'hl':'');invDueCls=(hov==='due'?'hl':'');
      fields=[F('Vendor','Wickspindle Displays','observed'),F('Invoice no.','INV-2207','observed'),
        s.date?F('Document date',s.date==='sep'?'Sep 10, 2026':'Oct 9, 2026','corrected',{hl:'date',note:'was 09/10/2026'}):F('Document date','09/10 or 10/09','ambiguous',{hl:'date'}),
        F('Terms','Net 30','observed'),F('Total','$1,860.00','observed'),F('Paid to date','$600.00','observed'),F('Balance due','$1,260.00','observed',{hl:'due'}),F('Currency','USD','declared',{note:'batch setting'})];
      checks=[{g:'✓',cls:'ok',t:'$1,320.00 + $300.00 + $240.00 = $1,860.00'},{g:'✓',cls:'ok',t:'$1,860.00 − $600.00 = $1,260.00, as printed'},{g:s.date?'✓':'!',cls:s.date?'ok':'wn',t:s.date?'Date chosen by you':'Date has two plausible readings'}];
      techLine='record r1 · source invoice-partial.pdf · document_date.candidates [2026-09-10, 2026-10-09] · route exception';
      changeLine=s.date?'Document date set to '+(s.date==='sep'?'Sep 10, 2026':'Oct 9, 2026')+' by you.':'None yet.';
    } else if(sel==='tansy'){
      pType='Forwarded email · receipt';pTitle='Tansyglass Market';pLead='Two receipts from this merchant arrived as an email and as a printed copy. Amounts check out; no currency is shown.';
      docName='email-receipt.eml';docMeta='Email · 1 message';dRc=true;dMail=true;
      rcPaperStyle='padding:22px 22px 20px;font-size:12px;line-height:1.6;color:#25282C';
      rcLines=[L('TANSYGLASS MARKET'),L('Order 88213'),L(' '),L('Glass tumblers ×4','24.00'),L('Linen napkins ×2','14.00'),L(' '),L('Subtotal','38.00','subtotal'),L('Tax','3.18','tax'),L('Total','41.18','total')];
      fields=[F('Merchant','Tansyglass Market','observed'),F('Date','Sep 19, 2026','observed'),F('Subtotal','$38.00','observed',{hl:'subtotal'}),F('Tax','$3.18','observed',{hl:'tax'}),F('Total','$41.18','observed',{hl:'total'}),
        s.tansy?F('Currency','USD','declared',{note:'declared by you'}):F('Currency','Not shown','absent')];
      checks=[{g:'✓',cls:'ok',t:'$38.00 + $3.18 = $41.18, as printed'},{g:s.tansy?'✓':'!',cls:s.tansy?'ok':'wn',t:s.tansy?'Currency declared as USD':'No currency symbol or code on either receipt'}];
      techLine='records r1 (eml), r1 (pdf) · currency.kind absent · route review';
      changeLine=s.tansy?'USD declared for both receipts.':'None yet.';
    } else if(sel==='failed'){
      pType='Unknown document';pTitle='corrupt-source.pdf';pLead='This file couldn’t be opened, so nothing was extracted from it.';docName='corrupt-source.pdf';docMeta='41 KB · 0 pages rendered';dFail=true;
    } else if(sel==='ready'){
      pType='Bank statement and receipts';pTitle=readyLeft.length+' records look clean';pLead='Arithmetic checks pass, nothing has two readings, and none has a possible match. Hover a row to see where it came from.';
      docName='bank-statement.pdf';docMeta='PDF · 11 transactions';dStmt=true;
    }
    const readyRows=[];let readyCount=0;
    if(sel==='ready'){
      const mkr=(id,name,sub,amt,hl)=>{const inc=!s.excl[id];if(inc)readyCount++;return {id,name,sub,amt,inc,enter:()=>set({hov:hl}),leave:()=>set({hov:null}),tog:()=>set({excl:Object.assign({},s.excl,{[id]:!s.excl[id]})})};};
      READY_IDS.filter(k=>!ap[k]).forEach(id=>{const b=bankName(id);if(b)readyRows.push(mkr(id,b[4],'Bank line · '+b[1],usd(b[3]),id));else if(id==='cash')readyRows.push(mkr(id,'Wrenflax Bread Shop','Receipt · Sep 09 · cash',usd(-14.75),null));else readyRows.push(mkr(id,'Mossquill Paper Goods','Receipt · Sep 10 · 3 line items',usd(-58.32),null));});
    }
    const stmt=BANK.map(b=>({d:b[1].slice(4)===''?'':b[1].slice(0,3)+' '+b[1].slice(4),desc:b[2],a:f2(b[3]).replace(/^/,b[3]<0?'−':''),bal:f2(balOf[b[0]]),cls:(hov===b[0]?'hl':'')}));
    // ---- action bar ----
    const key=sel;const parked=s.rs[key];
    const approveReady=(key==='tea'&&st.tea==='approve')||(key==='wick'&&st.wick==='approve')||(key==='tansy'&&st.tansy==='approve')||(key==='ready');
    const isDone=st[key]==='approved';
    const barApproved=isPane&&isDone;
    const barParked=isPane&&!isDone&&!!parked;
    const barApprove=isPane&&!isDone&&!parked&&key!=='failed';
    let approveLabel='Approve',approveWhy='',approveOff=false;
    if(key==='tea'){approveLabel=s.teaMode==='corrected'?'Approve corrected total':'Approve with derived total';approveOff=!s.teaMode;approveWhy=approveOff?'Accept or enter the total first.':'';}
    if(key==='wick'){approveLabel='Approve invoice';approveOff=!s.date;approveWhy=approveOff?'Choose the date first.':'';}
    if(key==='tansy'){approveLabel='Approve both receipts';approveOff=!s.tansy;approveWhy=approveOff?'Declare the currency first.':'';}
    if(key==='ready'){approveLabel='Approve '+readyCount+' records';approveOff=readyCount===0;approveWhy='';}
    const setApprove=(ids,text)=>this.setState(p=>{const a=Object.assign({},p.approved);ids.forEach(i=>a[i]=1);return {approved:a,hist:this.addH(p.hist,text)};});
    const unapprove=(ids,text)=>this.setState(p=>{const a=Object.assign({},p.approved);ids.forEach(i=>delete a[i]);return {approved:a,hist:this.addH(p.hist,text)};});
    const doApprove=()=>{
      if(key==='tea'){setApprove(['tea'],'Approved receipt-photo.png · Marshspindle Tea Stall ('+usd(teaAmt)+', '+(s.teaMode==='corrected'?'corrected':'derived')+')');}
      else if(key==='wick'){setApprove(['wick'],'Approved invoice-partial.pdf · Wickspindle Displays ($1,260.00 due)');}
      else if(key==='tansy'){setApprove(['tansy1','tansy2'],'Approved 2 receipts · Tansyglass Market');}
      else if(key==='ready'){const ids=READY_IDS.filter(k=>!ap[k]&&!s.excl[k]);setApprove(ids,'Approved '+ids.length+' clean records');this.toast(ids.length+' records approved');return;}
      this.toast('Approved');};
    const doWithdraw=()=>{const m={tea:['tea'],wick:['wick'],tansy:['tansy1','tansy2']}[key];if(m)unapprove(m,'Withdrew approval · '+NAMES[key]);};
    const park=(v)=>()=>set({rs:Object.assign({},s.rs,{[key]:v}),hist:this.addH(s.hist,(v==='needs_info'?'Marked needs info · ':'Rejected · ')+NAMES[key])});
    // ---- tea handlers ----
    const teaFixVal=parseFloat(s.teaFix);
    const teaShown=s.teaMode==='corrected'?'$'+f2(teaFixVal||0):'$12.34';
    // ---- match ----
    const matchApproved=!!ap.tip;
    const matchDecided=dec==='confirmed'||dec==='separate';
    // ---- export ----
    const unapp=19-apprCount;
    const expNotes=[];
    if(unapp>0)expNotes.push({g:'!',cls:'wn',t:unapp+' of 19 records aren’t approved yet. They’ll export marked “unreviewed”.'});
    if(sheetWarn)expNotes.push({g:'!',cls:'wn',t:'Coppicespun Bistro ($36.20) has an undecided match. Both rows export, flagged, so the payment may be counted twice.'});
    if(s.teaMode!=='corrected')expNotes.push({g:'ƒ',cls:'k-d',t:'Marshspindle Tea Stall’s total ($12.34) is calculated, not read. It’s marked “derived” in both files.'});
    if(!s.tansy)expNotes.push({g:'!',cls:'wn',t:'Two Tansyglass receipts have no currency.'});
    expNotes.push({g:'✓',cls:'ok',t:'Every source row is included. Matches never remove rows from the export.'});
    const csv=()=>{const h='record,date,counterparty,record_type,source_file,amount,value_origin,approval,match_status';const rows=recs.map(r=>[r.id,r.date,'"'+r.name+'"',r.type,r.file,r.inv?'':r.amt.toFixed(2),r.origin,ap[r.id]?'approved':'unreviewed',r.link].join(','));return [h].concat(rows).join('\n');};
    const json=()=>JSON.stringify({batch:'Hartwell & Finch Co. · September 2026',synthetic:true,records:recs.map(r=>({id:r.id,date:r.date,counterparty:r.name,record_type:r.type,source:r.file,amount:r.inv?null:r.amt,amount_due:r.inv?-r.amt:null,value_origin:r.origin,approval:ap[r.id]?'approved':'unreviewed',link:r.link})),history:s.hist},null,2);
    const dl=(name,text,mime)=>()=>{try{const b=new Blob([text],{type:mime});const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download=name;document.body.appendChild(a);a.click();document.body.removeChild(a);}catch(e){this.toast('Download isn’t available in this preview');}};
    const expFiles=[];
    if(s.expCsv)expFiles.push({name:'hartwell-finch-2026-09-cash-review.csv',meta:'19 rows · '+(csv().length/1024).toFixed(1)+' KB',dl:dl('hartwell-finch-2026-09-cash-review.csv',csv(),'text/csv')});
    if(s.expJson)expFiles.push({name:'hartwell-finch-2026-09-full.json',meta:'19 records with origins and history · '+(json().length/1024).toFixed(1)+' KB',dl:dl('hartwell-finch-2026-09-full.json',json(),'application/json')});
    const allDone=unapp===0&&!sheetWarn;
    // ---- processing ----
    const procFiles=FILES.map((f,i)=>{const done=s.proc>=i+3,read=!done&&s.proc>=i+1;const tone={ok:'ok',warn:'wn',err:'er',none:'m3'}[f[3]];return {name:f[0],isDone:done,isRead:read,isQ:!done&&!read,detail:done?f[1]+' · '+f[2]:read?'Reading…':'Waiting',dtone:done?(f[3]==='warn'?'wn':f[3]==='err'?'er':'m2'):'m3',glyph:f[3]==='ok'?'✓':f[3]==='warn'?'!':f[3]==='err'?'×':'–',tone};});
    const procDone=s.proc>=13;
    const fileRows=FILES.map(f=>({name:f[0],kind:f[1],detail:f[2],tone:{ok:'m2',warn:'wn',err:'er',none:'m3'}[f[3]],arrow:f[4]&&f[4]!=='done'?'→':'',pick:()=>{if(f[4]&&f[4]!=='done')set({nav:'review',sel:f[4]});}}));
    const accept=()=>set({teaMode:'accepted',hist:this.addH(s.hist,'Accepted calculated total $12.34 for Marshspindle Tea Stall as provisional (derived: subtotal + tax)')});
    return {
      isHome:s.screen==='home',isProc:s.screen==='proc',isWork:s.screen==='work',
      startUpload:this.start,openRecent:()=>set({screen:'work'}),goHome:()=>set({screen:'home'}),
      procTitle:procDone?'Here’s what we found':'Reading your documents',procSub:procDone?'11 files read. Originals are kept untouched.':'This usually takes under a minute.',
      procFiles,procDone,procBusy:!procDone,procCount:Math.min(11,Math.max(0,s.proc-2)),startReview:()=>set({screen:'work',sel:'match',nav:'review'}),
      exportBtnCls:allDone?'btn p':'btn',openExport:()=>set({exp:true,expStage:0}),
      toggleLegend:()=>set({legend:!s.legend}),legend:s.legend,
      navR:nav('review'),navS:nav('sheet'),navF:nav('files'),navH:nav('history'),
      goReview:()=>set({nav:'review'}),goSheet:()=>set({nav:'sheet'}),goFiles:()=>set({nav:'files'}),goHistory:()=>set({nav:'history'}),
      decLeftText:decLeft>0?decLeft+' to decide':'Done',rowCount:wsRows.length,histCount:s.hist.length,
      isReview:s.nav==='review',isSheet:s.nav==='sheet',isFiles:s.nav==='files',isHistory:s.nav==='history',
      headline,subline,contLabel,cont,
      hasDecide:decideItems.length>0,decideItems,hasApprove:approveItems.length>0,approveItems,hasApproved:approvedItems.length>0,approvedItems,
      failedOn:true,failedCls:'qi'+(sel==='failed'?' on':''),pickFailed,apprCount,apprPct:Math.round(apprCount/19*100)+'%',
      isDecision,isPane,
      matchFor:[{a:'Amount is identical.',b:'$36.20 on the receipt, $36.20 out of the bank.'},{a:'Merchant matches.',b:'Coppicespun Bistro on both.'},{a:'Same card.',b:'Ending 4417 on the receipt and the bank line.'},{a:'Dates fit.',b:'Bank posted 1 day after the receipt, inside the normal 0–7 days.'}],
      matchAgainst:[{a:'Only amount, name and card link them.',b:'Neither document names the other.'},{a:'Whose card is 4417?',b:'Nothing in this batch says it belongs to this client.'},{a:'The tip was added by hand.',b:'$5.96 on the receipt. The bank agrees to the cent, but check the original if unsure.'}],
      matchOpen:dec==='open'||dec==='unresolved'?true:false,matchDecided,
      confirmMatch:()=>set({dec:'confirmed',hist:this.addH(s.hist,'Confirmed match: Coppicespun Bistro receipt ↔ bank line Sep 16. Counted once ($36.20).')}),
      keepSeparate:()=>set({dec:'separate',hist:this.addH(s.hist,'Kept separate: Coppicespun Bistro receipt and bank line Sep 16. Bank line does not pay this receipt.')}),
      leaveOpen:()=>{set({dec:'unresolved',hist:this.addH(s.hist,'Left Coppicespun Bistro match unresolved')});this.toast('Left unresolved. Both rows stay blocked.');},
      undoMatch:()=>set({dec:'open',hist:this.addH(s.hist,'Reopened Coppicespun Bistro match decision')}),
      matchResultTitle:dec==='confirmed'?'Confirmed: one payment of $36.20':'Kept separate',
      matchResultSub:matchApproved?'Both records are approved.':dec==='confirmed'?'The receipt and bank line now count once. Both source rows stay visible.':'The bank line isn’t treated as paying this receipt. Both rows stay, and both can now be approved.',
      matchCanUndo:matchDecided&&!matchApproved,matchCanApprove:matchDecided&&!matchApproved,matchApproved,
      approveMatch:()=>{setApprove(['tip','r8'],'Approved receipt-tip.pdf and bank line Sep 16 · Coppicespun Bistro');this.toast('2 records approved');},
      withdrawMatch:()=>unapprove(['tip','r8'],'Withdrew approval · Coppicespun Bistro'),
      docName,docMeta,dStmt,dRc,dInv,dFail,dMail,stmt,stmtNote:dStmt,rcLines,rcWrapStyle,rcPaperStyle,mailDateCls:'',invDate,invDateCls,invDueCls,
      pType,pTitle,pLead,fields,checks,hasFields:fields.length>0,techLine,changeLine,
      iTea:sel==='tea',iWick:sel==='wick',iTansy:sel==='tansy',iFailed:sel==='failed',iReady:sel==='ready',
      teaShown,teaShownNote:s.teaMode==='corrected'?'entered by you':s.teaMode==='accepted'?'accepted as provisional':'provisional · calculated',
      teaIdle:!s.teaMode&&!s.fixing,teaFixing:!s.teaMode&&s.fixing,teaDone:!!s.teaMode,
      teaDoneText:s.teaMode==='corrected'?'Saved your correction ($'+f2(teaFixVal||0)+'). The original photo is kept.':'Accepted $12.34 as provisional. Exports flag it as calculated.',
      teaAccept:accept,teaStartFix:()=>set({fixing:true}),teaCancelFix:()=>set({fixing:false,teaFix:''}),teaFix:s.teaFix,
      teaType:(e)=>set({teaFix:e.target.value}),teaReason:(e)=>set({teaWhy:e.target.value}),teaFixBad:!(teaFixVal>0),
      teaSaveFix:()=>set({teaMode:'corrected',fixing:false,hist:this.addH(s.hist,'Corrected total · Marshspindle Tea Stall',{hasDiff:true,from:'unreadable',to:'$'+f2(teaFixVal),why:s.teaWhy})}),
      teaUndo:()=>set({teaMode:null,fixing:false,teaFix:'',hist:this.addH(s.hist,'Undid total decision · Marshspindle Tea Stall')}),
      optA:'opt'+(s.date==='sep'?' on':''),optB:'opt'+(s.date==='oct'?' on':''),
      pickA:()=>set({date:'sep',hist:this.addH(s.hist,'Corrected document date · Wickspindle Displays INV-2207',{hasDiff:true,from:'09/10/2026 (two readings)',to:'Sep 10, 2026',why:'chosen from candidates'})}),
      pickB:()=>set({date:'oct',hist:this.addH(s.hist,'Corrected document date · Wickspindle Displays INV-2207',{hasDiff:true,from:'09/10/2026 (two readings)',to:'Oct 9, 2026',why:'chosen from candidates'})}),
      wickDone:!!s.date,wickChosen:s.date==='sep'?'Sep 10, 2026':'Oct 9, 2026',wickUndo:()=>set({date:null,hist:this.addH(s.hist,'Reopened date choice · Wickspindle Displays')}),
      tansyOpen:!s.tansy,tansyDone:s.tansy,
      tansyDeclare:()=>set({tansy:true,hist:this.addH(s.hist,'Declared currency USD for 2 Tansyglass Market receipts')}),tansyUndo:()=>set({tansy:false,hist:this.addH(s.hist,'Undid currency declaration · Tansyglass Market')}),
      readyRows,readyCount,readyTotal:readyRows.length,
      barApprove,barParked,barApproved,approveLabel,approveOff,approveWhy,doApprove,doInfo:park('needs_info'),doReject:park('rejected'),doWithdrawState:()=>{const r=Object.assign({},s.rs);delete r[key];set({rs:r});},doWithdraw,
      parkedText:parked==='needs_info'?'Parked: needs more information.':'Rejected: won’t be used for posting.',
      wsRows,sumOut:usd(out),sumIn:usd(inn),sheetWarn,sheetWarnText:'Coppicespun Bistro appears twice ($36.20 as a receipt and as a bank line) until you decide the match. Money out may be overstated by $36.20.',
      fileRows,hist:s.hist.map(h=>({t:h.t,who:h.who,text:h.text,hasDiff:!!h.hasDiff,from:h.from||'',to:h.to||'',why:h.why||''})),
      expOpen:s.exp,expIdle:s.expStage===0,expBuilding:s.expStage===1,expReady:s.expStage===2,
      expTitle:allDone?'Everything is approved':'Export this batch',
      expLead:allDone?'All 19 records are approved and every match is decided.':'You can export now. Anything unfinished is marked clearly in the files.',
      expNotes,expCsv:s.expCsv,expJson:s.expJson,togCsv:()=>set({expCsv:!s.expCsv}),togJson:()=>set({expJson:!s.expJson}),expNone:!s.expCsv&&!s.expJson,
      closeExport:()=>set({exp:false,expStage:0}),
      runExport:()=>{set({expStage:1,hist:this.addH(s.hist,'Created export ('+[s.expCsv?'CSV':null,s.expJson?'JSON':null].filter(Boolean).join(' + ')+')')});clearTimeout(this._y);this._y=setTimeout(()=>set({expStage:2}),1500);},
      expFiles,expCaveat:unapp>0||sheetWarn,expCaveatText:unapp>0?unapp+' records are marked unreviewed in these files. Finish review and export again for a clean set.':'One match is undecided and flagged in the files.',
      toastOn:!!s.toast,toast:s.toast||''
    };
  }
}
