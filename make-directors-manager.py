#!/usr/bin/env python3
"""make-directors-manager.py — generate the COMMs-facing Directors board manager.

Emits a single self-contained `directors-manager.html` that a COMMs person
DOUBLE-CLICKS (works on file://, no server). It loads the current directors
roster (from site-data/directors.json, built by tools/board/build_seed.py) and
lets COMMs:

  - reorder people (move up / down),
  - remove a person,
  - add a person,
  - edit each person's name, role (EN+ID), short card bio (EN+ID), photo
    (in-form upload), and the 9 structured profile fields (EN+ID each).

On "Save changes" it downloads an updated `directors.json` (photos embedded as
data URLs for any newly uploaded image) for GDI to feed to the board build.

Usage:  python3 make-directors-manager.py [-o directors-manager.html]

Follows the no-redesign rule: the form never exposes modal namespaces or page
markup — the build owns that. Like the vacancy manager, this form is STATEFUL,
so after each deploy re-copy the regenerated manager into OneDrive _Templates/.
"""

import argparse
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = os.path.join(HERE, "site-data/directors.json")

# The 9-field profile schema, with human labels for the form (EN label shown;
# ID label shown as the Indonesian column header). Keys match the seed.
FIELDS = [
    ("period_in_office", "Period in Office", "Periode Jabatan"),
    ("age", "Age", "Usia"),
    ("nationality", "Nationality", "Kewarganegaraan"),
    ("domicile", "Domicile", "Domisili"),
    ("legal_basis_appointment", "Legal Basis Appointment", "Dasar Hukum Pengangkatan"),
    ("education_history", "Education History", "Riwayat Pendidikan"),
    ("concurrent_position", "Concurrent Position", "Rangkap Jabatan"),
    ("work_experience", "Work Experience", "Pengalaman Kerja"),
    ("affiliate_relationship", "Affiliate Relationship", "Hubungan Afiliasi"),
]

TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Vale — Directors Manager</title>
<style>
 :root{--green:#0a5c36;--gold:#e6b400}
 *{box-sizing:border-box}
 body{font-family:"Segoe UI",Arial,sans-serif;margin:0;color:#1f1f1f;background:#f4f8f5}
 header{background:var(--green);color:#fff;padding:16px 24px}
 header h1{margin:0;font-size:20px}
 main{max-width:960px;margin:20px auto;padding:0 16px}
 .note{font-size:13px;color:#555;margin:6px 0 14px}
 .warn{background:#fff8e1;border:1px solid var(--gold);padding:8px 10px;border-radius:4px}
 .card{background:#fff;border:1px solid #cfcfcf;border-radius:6px;margin:14px 0;overflow:hidden}
 .card.rm{opacity:.5;outline:2px solid #c00}
 .card>.head{display:flex;align-items:center;gap:10px;background:#eef5ef;padding:8px 12px;border-bottom:1px solid #d7e4d9}
 .card>.head .nm{font-weight:600;flex:1;font-size:15px}
 .card>.head .role{color:#555;font-size:13px}
 .body{padding:12px 14px;display:none}
 .card.open .body{display:block}
 .grid{display:grid;grid-template-columns:1fr 1fr;gap:10px 16px}
 label{display:block;font-size:12px;color:var(--green);font-weight:600;margin:8px 0 2px}
 input[type=text],textarea{width:100%;padding:6px 8px;border:1px solid #bbb;border-radius:4px;font:inherit}
 textarea{min-height:48px;resize:vertical}
 .photo{display:flex;align-items:center;gap:12px;margin:6px 0}
 .photo img{width:72px;height:72px;object-fit:cover;border:1px solid #bbb;border-radius:4px;background:#fafafa}
 .fld{border-top:1px solid #eee;padding-top:6px;margin-top:6px}
 .fld .lab{font-size:12px;font-weight:600;color:#333}
 button{background:var(--green);color:#fff;border:0;border-radius:4px;padding:7px 13px;font-size:14px;cursor:pointer}
 button.sec{background:var(--gold);color:#1f1f1f}
 button.lnk{background:none;color:var(--green);padding:3px 6px;text-decoration:underline;font-size:13px}
 button.danger{background:#c0392b}
 .headbtns{display:flex;gap:4px}
 .bar{position:sticky;bottom:0;background:#fff;border-top:2px solid var(--green);padding:12px 16px;display:flex;gap:10px;justify-content:flex-end;flex-wrap:wrap}
 @media(max-width:640px){.grid{grid-template-columns:1fr}}
</style></head><body>
<header><h1>Directors Manager — valeindonesia.com/board-of-directors</h1></header>
<main>
 <p class="note warn">This form shows the Directors board live on the site
   <b>as of __GENERATED__</b>. If it looks out of date, ask GDI to send a fresh copy
   before editing. Changes here only take effect once GDI publishes them.</p>
 <p class="note">Click a person to expand and edit. Use <b>▲ ▼</b> to reorder,
   <b>Remove</b> to delete, and <b>+ Add director</b> at the bottom. Fill both the
   English and Indonesian columns. When done, <b>Save changes</b> downloads a file
   to send back to GDI.</p>
 <div id="people"></div>
 <p><button class="sec" onclick="addPerson()">+ Add director</button></p>
</main>
<div class="bar">
 <button class="sec" onclick="if(confirm('Discard all edits and reload?'))location.reload()">Reset</button>
 <button onclick="save()">Save changes (download directors.json)</button>
</div>
<script>
const SEED = __SEED__;
const FIELDS = __FIELDS__;
let people = JSON.parse(JSON.stringify(SEED.people));
const esc = s => (s||'').replace(/[&<>"]/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const root = document.getElementById('people');

function blankPerson(){
  const p = {id:'', name:'', photo:'', photo_data:'', role_en:'', role_id:'',
    bio_short_en:'', bio_short_id:'', update_note_en:'', update_note_id:'', profile:{}};
  FIELDS.forEach(f=> p.profile[f[0]]={value_en:'', value_id:''});
  return p;
}

function render(){
  root.innerHTML='';
  people.forEach((p,i)=>{
    const card=document.createElement('div');
    card.className='card'+(p._rm?' rm':'');
    const photo = p.photo_data || (p.photo? '/'+p.photo.replace(/^\//,'') : '');
    let fieldsHtml='';
    FIELDS.forEach(f=>{
      const v=p.profile[f[0]]||{value_en:'',value_id:''};
      fieldsHtml += '<div class="fld"><div class="lab">'+esc(f[1])+' / '+esc(f[2])+'</div>'+
        '<div class="grid"><div><textarea data-fld="'+f[0]+'" data-lang="en">'+esc(v.value_en)+'</textarea></div>'+
        '<div><textarea data-fld="'+f[0]+'" data-lang="id">'+esc(v.value_id)+'</textarea></div></div></div>';
    });
    card.innerHTML =
      '<div class="head">'+
        '<span class="nm">'+(esc(p.name)||'<i>(new director)</i>')+'</span>'+
        '<span class="role">'+esc(p.role_en)+'</span>'+
        '<span class="headbtns">'+
          '<button class="lnk" data-act="up">▲</button>'+
          '<button class="lnk" data-act="down">▼</button>'+
          '<button class="lnk" data-act="edit">Edit</button>'+
          '<button class="lnk" data-act="rm">'+(p._rm?'Undo':'Remove')+'</button>'+
        '</span>'+
      '</div>'+
      '<div class="body">'+
        '<div class="photo"><img src="'+esc(photo)+'" alt="" onerror="this.style.visibility=\'hidden\'">'+
          '<div><label>Photo</label><input type="file" accept="image/*" data-act="photo">'+
          '<div class="note">Leave empty to keep the current photo.</div></div></div>'+
        '<div class="grid">'+
          '<div><label>Name</label><input type="text" data-k="name" value="'+esc(p.name)+'"></div>'+
          '<div><label>Name (ID, only if different)</label><input type="text" data-k="name_id" value="'+esc(p.name_id||'')+'"></div>'+
          '<div><label>Role — English</label><input type="text" data-k="role_en" value="'+esc(p.role_en)+'"></div>'+
          '<div><label>Role — Indonesian</label><input type="text" data-k="role_id" value="'+esc(p.role_id)+'"></div>'+
          '<div><label>Card bio — English</label><textarea data-k="bio_short_en">'+esc(p.bio_short_en)+'</textarea></div>'+
          '<div><label>Card bio — Indonesian</label><textarea data-k="bio_short_id">'+esc(p.bio_short_id)+'</textarea></div>'+
        '</div>'+
        '<h4 style="color:var(--green);margin:14px 0 2px">Full profile (modal)</h4>'+
        fieldsHtml+
      '</div>';
    // wire header buttons
    card.querySelectorAll('.head [data-act]').forEach(b=>{
      b.onclick=(ev)=>{ev.stopPropagation(); act(i,b.dataset.act,card);};
    });
    card.querySelector('.head .nm').onclick=()=>card.classList.toggle('open');
    card.querySelector('.head .role').onclick=()=>card.classList.toggle('open');
    // wire field inputs
    card.querySelectorAll('[data-k]').forEach(el=>{
      el.oninput=()=>{ p[el.dataset.k]=el.value; if(el.dataset.k==='name') card.querySelector('.nm').innerHTML=esc(el.value)||'<i>(new director)</i>'; };
    });
    card.querySelectorAll('textarea[data-fld]').forEach(el=>{
      el.oninput=()=>{ p.profile[el.dataset.fld][el.dataset.lang==='en'?'value_en':'value_id']=el.value; };
    });
    card.querySelector('[data-act="photo"]').onchange=(ev)=>{
      const file=ev.target.files[0]; if(!file) return;
      const rd=new FileReader();
      rd.onload=()=>{ p.photo_data=rd.result; p.photo_name=file.name; render(); keepOpen(i); };
      rd.readAsDataURL(file);
    };
    root.appendChild(card);
  });
}
function keepOpen(i){ const c=root.children[i]; if(c) c.classList.add('open'); }
function act(i,a,card){
  if(a==='up' && i>0){ [people[i-1],people[i]]=[people[i],people[i-1]]; render(); }
  else if(a==='down' && i<people.length-1){ [people[i+1],people[i]]=[people[i],people[i+1]]; render(); }
  else if(a==='edit'){ card.classList.toggle('open'); }
  else if(a==='rm'){ people[i]._rm=!people[i]._rm; render(); }
}
function addPerson(){ people.push(blankPerson()); render(); keepOpen(people.length-1); }

async function save(){
  const out = people.filter(p=>!p._rm).map(p=>{
    const o={...p}; delete o._rm;
    // if a new photo was uploaded, carry it as photo_data + photo_name; the build
    // writes it to the blob folder. Otherwise keep the existing photo path.
    return o;
  });
  if(!out.length){ alert('A board must have at least one person.'); return; }
  const payload = {_meta:{...SEED._meta, generated:new Date().toISOString().slice(0,10),
    source:'directors-manager'}, people: out};
  const json = JSON.stringify(payload,null,2);
  // Hosted on claude.ai (e.g. opened from an iPad): save through the downloads
  // capability. Opened locally (file:// double-click): fall back to a blob link.
  let dl=null;
  try{ dl = window.claude && await window.claude.use('downloads'); }catch(e){}
  if(dl){
    try{ await dl.save({filename:'directors.json', data:json});
         alert('Saved directors.json. Send it to GDI.'); }
    catch(e){ if(e&&e.code!=='declined') alert('Save failed: '+(e.message||e.code||e)); }
    return;
  }
  const blob=new Blob([json],{type:'application/json'});
  const a=document.createElement('a'); a.href=URL.createObjectURL(blob);
  a.download='directors.json'; a.click();
}
render();
</script>
</body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", default="directors-manager.html")
    args = ap.parse_args()
    if not os.path.isfile(SEED):
        print("ERROR: %s not found — run tools/board/build_seed.py first"
              % SEED, file=sys.stderr)
        sys.exit(1)
    seed = json.load(open(SEED, encoding="utf-8"))
    html = (TEMPLATE
            .replace("__SEED__", json.dumps(seed, ensure_ascii=False))
            .replace("__FIELDS__", json.dumps(FIELDS, ensure_ascii=False))
            .replace("__GENERATED__", datetime.date.today().isoformat()))
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(html)
    print("Wrote %s (%d directors)." % (args.out, len(seed["people"])))
    print("Give this file to COMMs to double-click; they Save -> directors.json.")


if __name__ == "__main__":
    main()
