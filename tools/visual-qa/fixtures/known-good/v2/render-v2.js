// Local renders only. Does not publish or modify original files.
const { chromium } = require('/usr/local/lib/pnpm/5/.pnpm/playwright@1.63.0-alpha-2026-08-31/node_modules/playwright');
const fs = require('fs');
const path = require('path');
const dir = __dirname;
const data = JSON.parse(fs.readFileSync(path.join(dir,'data-v2.json'),'utf8'));

(async()=>{
 const browser=await chromium.launch({executablePath:'/usr/bin/google-chrome',args:['--allow-file-access-from-files']});
 const jobs=[];
 for(const id of ['1','3','3b']) {
   jobs.push({id,format:'4x5',theme:'parchment'});
   jobs.push({id,format:'9x16',theme:'dark'});
 }
 const report={};
 async function open(page,format,theme,d,layer='all',extra=''){
   const url='file://'+path.join(dir,'khabar-'+format+'-v2.html')+'?theme='+theme+'&layer='+layer+'&d='+encodeURIComponent(JSON.stringify(d))+extra;
   await page.goto(url);
   await page.waitForFunction(()=>document.body.dataset.ready==='1'||document.body.dataset.error);
   const err=await page.evaluate(()=>document.body.dataset.error);
   if(err) throw new Error(err);
 }
 for(const j of jobs){
   const height=j.format==='9x16'?1920:1350;
   const page=await browser.newPage({viewport:{width:1080,height},deviceScaleFactor:1});
   const d=String(j.id)==='1'?{...data[j.id],storyTargetLines:4}:data[j.id];
   await open(page,j.format,j.theme,d);
   const name='khabar-'+j.id+'-'+j.format+'-'+j.theme+'-v2';
   const m=await page.evaluate(()=>{
     const rect=r=>[r.left,r.top,r.right,r.bottom].map(x=>+x.toFixed(2));
     const box=e=>rect(e.getBoundingClientRect());
     function info(e){
       const s=getComputedStyle(e), r=document.createRange();r.selectNodeContents(e);
       return {text:e.textContent,box:box(e),textBox:rect(r.getBoundingClientRect()),lines:(e.children.length && e.id!=='story')?null:lineCount(e),
         font:s.fontFamily,size:parseFloat(s.fontSize),lineHeight:s.lineHeight,weight:s.fontWeight,color:s.color,
         align:s.textAlign,letterSpacing:s.letterSpacing,whiteSpace:s.whiteSpace,overflow:s.overflow};
     }
     const b=document.querySelector('.column');
     const result={
       stage:{box:box(document.querySelector('#stage')),background:getComputedStyle(document.querySelector('#stage')).backgroundColor},
       panel:{box:box(document.querySelector('#panel')),background:getComputedStyle(document.querySelector('#panel')).backgroundColor},
       content:box(document.querySelector('.content')),column:box(b),
       watermark:getComputedStyle(document.querySelector('.khatam')).opacity,
       watermarkColor:getComputedStyle(document.querySelector('.khatam')).backgroundColor,
       grain:getComputedStyle(document.querySelector('.grain')).opacity,
       fonts:[...document.fonts].map(f=>({family:f.family,status:f.status}))
     };
     for(const id of ['kicker','story','bridge','rule','verses','poet','source']){
       const e=document.getElementById(id); result[id]=info(e); result[id].hidden=e.hidden;
     }
     result.footer=box(document.querySelector('footer'));
     result.wordmark=box(document.querySelector('.wordmark'));
     const cs=[...document.querySelectorAll('.couplet')];
     result.couplets=cs.map(c=>box(c));
     result.hems=[...document.querySelectorAll('.hem')].map(h=>{
       const s=h.firstElementChild, hs=getComputedStyle(h), x=info(s);
       x.element=box(h); x.part=h.className; x.align=hs.textAlign;
       x.paddingInline=[hs.paddingLeft,hs.paddingRight];
       const g=inkBounds(h);
       x.ink=[g.left,g.top,g.right,g.bottom].map(v=>+v.toFixed(2));
       x.inkVertical=[x.ink[1],x.ink[3]];
       return x;
     });
     result.hemGaps=cs.map((c,i)=>+(result.hems[i*2+1].ink[1]-result.hems[i*2].ink[3]).toFixed(2));
     result.baytGaps=cs.slice(1).map((c,i)=>+(result.hems[(i+1)*2].ink[1]-result.hems[(i+1)*2-1].ink[3]).toFixed(2));
     result.mark=info(document.querySelector('.wordmark span'));
     result.spacingFactor=Number(document.body.dataset.spacingFactor);
     result.panel.border=getComputedStyle(document.querySelector('#panel')).borderTopWidth;
     result.verseIds=cs.map(c=>c.dataset.verseId);
     const gloss=document.querySelector('.story .gloss');
     result.gloss=gloss?info(gloss):null;
     const end=document.querySelector('#rule-end');
     result.endRule=end.hidden?null:info(end);
     return result;
   });
   await page.screenshot({path:path.join(dir,name+'.png'),clip:{x:0,y:0,width:1080,height}});
   await page.evaluate(()=>{document.documentElement.classList.add('layer-content');document.body.classList.add('layer-content');});
   await page.screenshot({path:'/tmp/'+name+'-content.png',omitBackground:true,clip:{x:0,y:0,width:1080,height}});
   report[name]=m;
   await page.close();
 }

 // Additional checks: single bayt, long hemistich, whitespace, themes and empty bridge.
 const tests=[];
 for(const format of ['4x5','9x16']){
  for(const theme of ['parchment','dark']){
   const page=await browser.newPage({viewport:{width:1080,height:format==='9x16'?1920:1350},deviceScaleFactor:1});
   const d=structuredClone(data[1]);
   d.verses=[d.verses[0]];
   d.verses[0].sadr=d.verses[0].sadr+' '+d.verses[0].sadr.split(' ').slice(2,3).concat(d.verses[0].sadr.split(' ').slice(0,2)).join(' ');
   d.story="رَوى صاحبُ الأغاني أنّ هندًا [أمَّ الملك عمرو بن هند] قالت: «ناوليني يا ليلى ذلك الطبق»، فقالت ليلى: «لتقم صاحبة الحاجة إلى حاجتها»، فأعادت عليها وألحّت، فصاحت ليلى: «واذلّاه يا لتغلب!»، فوثب عمرو بن كلثوم إلى سيفٍ لعمرو بن هند معلّقٍ بالرواق فضرب به رأس عمرو بن هند.";
   d.poet='  '+d.poet.split(' ').join('  \u00a0 ')+'  ';
   delete d.bridge;
   await open(page,format,theme,d);
   tests.push(await page.evaluate(({format,theme})=>{
     const hs=[...document.querySelectorAll('.hem')];
     return {format,theme,singleBayt:document.querySelectorAll('.couplet').length===1,
       storySize:parseFloat(getComputedStyle(document.querySelector('#story')).fontSize),
       storyLines:lineCount(document.querySelector('#story')),
       verseSize:parseFloat(getComputedStyle(document.querySelector('#verses')).fontSize),
       hemLines:hs.map(h=>lineCount(h.firstElementChild)),
       fits:hs.every(h=>{const a=h.getBoundingClientRect(),b=h.firstElementChild.getBoundingClientRect();return b.left>=a.left&&b.right<=a.right;}),
       poet:document.querySelector('#poet').textContent,
       bridgeEmpty:document.querySelector('#bridge').hidden&&document.querySelector('#bridge').textContent==='',
       background:getComputedStyle(document.querySelector('#stage')).backgroundColor};
   },{format,theme}));
   await page.close();
  }
 }
 fs.writeFileSync(path.join(dir,'measurements-v2.json'),JSON.stringify({report,tests},null,2)+'\n');
 for(const [name,m] of Object.entries(report)){
   console.log(name,JSON.stringify({column:m.column,story:[m.story.size,m.story.lines],verse:m.verses.size,hems:m.hems.map(h=>[h.lines,h.textBox,h.inkVertical]),gaps:[m.hemGaps,m.baytGaps]}));
 }
 console.log('tests',JSON.stringify(tests));
 await browser.close();
})().catch(e=>{console.error(e);process.exit(1)});
