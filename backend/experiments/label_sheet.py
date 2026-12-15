"""Make a local page for labelling clips by hand: `python -m experiments.label_sheet car_park`.

Open the printed HTML file, fill it in, and save the downloaded JSON in `experiments/labels/`.
The page shows no AI answers, so the labels stay independent.
"""
from __future__ import annotations

import base64
import json
import sys
import tempfile
from pathlib import Path

from app.config import BACKEND_ROOT

from .evaluate_vision import CLIPS, clip_packets

_PAGE = """<!doctype html><meta charset="utf-8"><title>Label __CLIP__</title>
<style>body{font:16px system-ui;max-width:860px;margin:24px auto;padding:0 16px}img{width:100%}section{border-top:1px solid #ccc;padding:16px 0}
label{display:block;margin:8px 0}input{font:inherit;padding:6px;width:100%;box-sizing:border-box}button{font:inherit;padding:8px 14px;margin:4px 8px 4px 0}</style>
<h1>Label: __CLIP__</h1>
<p>Write what <b>you</b> see. Vehicles: one per item, colour and type, separated by commas, e.g. <code>white suv, blue car, white bicycle</code>. Leave empty if there are none. Count every person, also small or half hidden.</p>
<label>Your name <input id="who"></label>
<div id="list"></div>
<label>Different vehicles (bicycles too) in the whole clip <input id="distinct" type="number" min="0"></label>
<button onclick="save()">Download JSON</button>
<script>
const frames=__FRAMES__, list=document.getElementById('list');
frames.forEach((f,i)=>{const s=document.createElement('section');s.innerHTML=`<h2>Second ${f.index}</h2><img src="data:image/jpeg;base64,${f.image}">
<button type="button">Same as previous</button><label>People <input class="p" type="number" min="0"></label><label>Vehicles <input class="v"></label>`;
s.querySelector('button').onclick=()=>{const b=list.children[i-1];if(b)for(const c of ['.p','.v'])s.querySelector(c).value=b.querySelector(c).value};list.append(s)});
function save(){const rows=[...list.children].map((s,i)=>({frame_index:frames[i].index,people:s.querySelector('.p').value,vehicles:s.querySelector('.v').value.split(',').map(x=>x.trim()).filter(Boolean),hazards:[]}));
const gap=rows.find(r=>r.people==='');if(gap)return alert('Fill in the people count for second '+gap.frame_index);
const d=document.getElementById('distinct').value,w=document.getElementById('who').value;if(d===''||!w)return alert('Fill in your name and the number of different vehicles');
rows.forEach(r=>r.people=Number(r.people));
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({clip:'__CLIP__',labelled_by:w,distinct_vehicles:Number(d),frames:rows},null,1)]));a.download='__CLIP__.json';a.click()}
</script>"""


def main(clip: str) -> None:
    with tempfile.TemporaryDirectory() as folder:
        packets, _ = clip_packets(clip, Path(folder), "label")
        # Label the frames every method analyses, so one set of labels scores all of them.
        frames = [{"index": p.frame_index, "image": base64.b64encode(Path(p.image_path).read_bytes()).decode()} for p in packets if p.is_keyframe]
    target = BACKEND_ROOT / "data" / "eval" / f"label_{clip}.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_PAGE.replace("__CLIP__", clip).replace("__FRAMES__", json.dumps(frames)), encoding="utf-8")
    print(f"{len(frames)} frames to label: {target}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in CLIPS else "car_park")
