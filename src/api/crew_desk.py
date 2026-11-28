"""Same-origin staff interface. Credentials are entered per action and never saved."""
import html
import secrets

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from src.learning.crew import AGENTS


router = APIRouter()

FIELDS = (
    ("case_ref", "Case reference", "Use an internal job, call or order reference."),
    ("trigger", "Question or situation", "Include the machine variant, route or process where this applies."),
    ("observation", "Confirmed outcome", "Describe what actually happened."),
    ("evidence", "Evidence reference", "Identify the job record, manual page or other source a reviewer can check."),
    ("lesson", "Proposed guidance", "What should this agent do next time?"),
    ("near_miss", "Similar case with a different answer", "Give a specific example where this guidance would be wrong."),
)

PAGE = """<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Agent review | AutoTrade Solutions</title><style nonce="NONCE">
*{box-sizing:border-box}body{margin:0;background:#f4f6f6;color:#182929;font:16px/1.5 system-ui,sans-serif}
header{background:#142f32;color:white;padding:1rem max(calc((100vw - 58rem)/2),1rem);font-weight:650}
main{max-width:60rem;margin:2rem auto;padding:0 1rem}h1,h2,h3{line-height:1.18}h1{font-size:2rem}
section,details.panel{background:white;border:1px solid #ccd7d8;border-radius:8px;padding:clamp(1rem,3vw,2rem);margin:1rem 0}
input,select,button{font:inherit}label,summary{font-weight:650}input,select{display:block;width:100%;padding:.6rem;border:1px solid #849898;border-radius:4px;background:white;color:inherit}
[hidden]{display:none!important}small{display:block;color:#425b5c;margin:.15rem 0 .45rem}.fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}
button{padding:.65rem 1rem;background:#125957;border:0;border-radius:4px;color:white;cursor:pointer;margin:.7rem 0}
button:disabled{opacity:.55;cursor:wait}button:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #1d7fbd;outline-offset:2px}
fieldset{border:0;margin:0;padding:0;min-width:0}summary{cursor:pointer}li{margin:.6rem 0}
.gap{overflow-wrap:anywhere}p[role=status]{margin:.35rem 0}.wide{margin:1rem 0}
@media(max-width:600px){.fields{grid-template-columns:1fr}main{margin:1rem auto}}
</style></head><body><header>AutoTrade Solutions</header><main><h1>Agent review</h1>
<section><h2>Propose a lesson</h2><p>Use a confirmed outcome. Remove customer names, phone numbers and addresses before submitting.</p>
<form id="review" autocomplete="off"><fieldset id="editor"><div class="wide"><label for="agent">Agent</label>
<select id="agent">OPTIONS</select><small id="native-note" hidden>Use a confirmed native-app outcome. Applying the lesson in the app requires its own integration.</small></div><div class="fields">FIELDS</div>
<div class="wide"><label for="token">Selected agent’s outcome token</label>
<input id="token" type="password" required autocomplete="off" spellcheck="false"></div>
<button type="submit">Send for review</button></fieldset></form><p id="status" role="status"></p></section>
<details class="panel"><summary>Jay’s flagged and escalated answers</summary><p>Find the original answer and use its case reference for a lesson.</p>
<form id="load" autocomplete="off"><label for="operator">Jay operator token</label>
<input id="operator" type="password" required autocomplete="off" spellcheck="false"><button>Load recent cases</button></form>
<p id="gap-status" role="status"></p><ol id="gaps"></ol></details></main>
<script nonce="NONCE">
const byId=id=>document.getElementById(id);
const review=byId('review'), editor=byId('editor'), agent=byId('agent'), status=byId('status');
const fields=Array.from(review.querySelectorAll('[data-field]'));
let activeAgent=agent.value;
function showScope(){byId('native-note').hidden=!['max','ask-autotrade'].includes(agent.value);}
showScope();
function hasDraft(){return fields.some(f=>f.value.trim());}
function clearDraft(){for(const f of fields)f.value='';byId('token').value='';status.textContent='';}
agent.addEventListener('change',()=>{
 if(hasDraft()&&!confirm('Discard this draft and switch agents?')){agent.value=activeAgent;return;}
 clearDraft();activeAgent=agent.value;showScope();
});
async function request(path,token,options={}){
 const result=await fetch(path,{...options,credentials:'omit',redirect:'error',cache:'no-store',
   headers:{Authorization:'Bearer '+token,...(options.body?{'Content-Type':'application/json'}:{})}});
 if(!result.ok){
  const detail=(await result.json().catch(()=>({}))).detail;
  throw Error(typeof detail==='string'?detail:'Request failed ('+result.status+'). Check the credentials and fields.');
 }
 return result.json();
}
review.addEventListener('submit',async e=>{
 e.preventDefault();const selected=agent.value;
 const body=Object.fromEntries(fields.map(f=>[f.id,f.value.trim()]));
 const token=byId('token').value;byId('token').value='';editor.disabled=true;
 status.textContent='Sending for review…';
 try{
  await request('/crew/'+encodeURIComponent(selected)+'/outcomes',token,{method:'POST',body:JSON.stringify(body)});
  clearDraft();status.textContent='Submitted for '+selected+' review. Case '+body.case_ref+'.';
 }catch(error){status.textContent=error.message;}
 finally{editor.disabled=false;}
});
const load=byId('load'), queue=byId('gaps'), gapStatus=byId('gap-status');
function textElement(parent,tag,text){
 const elem=document.createElement(tag);elem.textContent=text;parent.append(elem);return elem;
}
function renderGap(row){
 const item=document.createElement('li');item.className='gap';const details=document.createElement('details');item.append(details);
 textElement(details,'summary',String(row.question||'Question unavailable'));
 textElement(details,'p','Spoken answer — '+String(row.answer?.say_now||'Unavailable'));
 if(row.flag_note)textElement(details,'p','Staff note — '+String(row.flag_note));
 if(Array.isArray(row.sources)&&row.sources.length)textElement(details,'p','Sources — '+row.sources.join(', '));
 if(row.id){
  textElement(details,'p','Case '+String(row.id));
  const use=textElement(details,'button','Use case reference');use.type='button';
  use.onclick=()=>{
   if(editor.disabled)return;
   if(hasDraft()&&!confirm('Replace this draft with the selected case reference?'))return;
   clearDraft();agent.value='jay';activeAgent='jay';showScope();byId('case_ref').value=String(row.id);byId('trigger').focus();
  };
 }
 queue.append(item);
}
load.addEventListener('submit',async e=>{
 e.preventDefault();const button=load.querySelector('button'), token=byId('operator').value;
 byId('operator').value='';button.disabled=true;queue.replaceChildren();gapStatus.textContent='Loading cases…';
 try{const result=await request('/gaps',token);for(const row of result.gaps)renderGap(row);
  gapStatus.textContent=result.gaps.length+' recent cases';}
 catch(error){gapStatus.textContent=error.message;}finally{button.disabled=false;}
});
</script></body></html>"""


@router.get("/crew/review", response_class=HTMLResponse, include_in_schema=False)
def crew_review_desk():
    nonce = secrets.token_urlsafe(24)
    names = {'ask-autotrade': 'Ask AutoTrade'}
    options = "".join(
        f'<option value="{html.escape(name, quote=True)}">{names.get(name, name.title())}</option>'
        for name in AGENTS
    )
    fields = "".join(
        f'<div><label for="{name}">{html.escape(label)}</label>'
        f'<small id="{name}-hint">{html.escape(hint)}</small>'
        f'<input id="{name}" aria-describedby="{name}-hint" data-field required maxlength="2000"></div>'
        for name, label, hint in FIELDS
    )
    return HTMLResponse(
        PAGE.replace("NONCE", nonce).replace("OPTIONS", options).replace("FIELDS", fields),
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": (
                f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                "connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'"
            ),
        },
    )
