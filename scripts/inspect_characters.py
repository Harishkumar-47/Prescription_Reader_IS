"""Verify a local CTC checkpoint and export approximate training-letter crops.

These are review proposals, not human character annotations. No validation or
test crop is exported. Do not train on these as ground truth.
"""
from pathlib import Path
from collections import Counter
import hashlib
import json
import torch
from PIL import Image
from train_characters import CharacterReader, decode, pixels, prepare


def intervals(ids,width):
    """Partition around CTC emissions. A blank can separate repeated letters."""
    peaks=[i for i,k in enumerate(ids) if k and (i==0 or k!=ids[i-1])]
    if not peaks:
        return []
    edges=[0]+[round((a+b+1)*width/(2*len(ids))) for a,b in zip(peaks,peaks[1:])]+[width]
    return [(l,r) for l,r in zip(edges,edges[1:])]


@torch.inference_mode()
def inspect(root,folder):
    torch.set_num_threads(2)
    state=torch.load(folder/"best.pt",map_location="cpu",weights_only=True)
    alphabet=state["alphabet"]
    model=CharacterReader(alphabet).eval()
    model.load_state_dict(state["model"])
    meta=json.loads((folder/"manifest.json").read_text())
    sets,manifest=prepare(root)
    if meta["manifest"]!=manifest or meta["alphabet"]!=alphabet:
        raise ValueError("Corpus or vocabulary changed")
    counts=Counter()
    train_names={n for _,n in sets["Training"]}
    out=folder/"letter_review"
    out.mkdir(exist_ok=True)
    proposals=[]
    for split,examples in sets.items():
        records=[r for r in manifest if r[0]==split]
        for j in range(0,len(examples),48):
            batch=examples[j:j+48]
            paths=model(torch.stack([x for x,_ in batch])).argmax(-1).T.tolist()
            for (x,name),ids,(_,_,filename,key,_) in zip(batch,paths,records[j:j+48]):
                hit=decode(ids,alphabet)==name
                if split=="Validation":
                    prefix="seen" if name in train_names else "unseen"
                    counts[prefix+"_correct"]+=int(hit)
                    counts[prefix+"_total"]+=1
                elif hit:
                    with Image.open(root/filename) as image:
                        for pos,(letter,(left,right)) in enumerate(zip(name,intervals(ids,image.width))):
                            if not letter.isascii() or not letter.isalpha() or right<=left:
                                continue
                            file=f"{letter}_{key}_{pos}.png"
                            image.crop((left,0,right,image.height)).save(out/file)
                            proposals.append([file,filename,pos,left,right,"unreviewed"])
    (out/"index.json").write_text(json.dumps(proposals))
    scores=json.loads((folder/"history.json").read_text())
    expected=scores[state["epoch"]-1]["validation_correct"]
    if counts["seen_correct"]+counts["unseen_correct"]!=expected:
        raise ValueError("Reloaded validation count differs")
    summary=dict(counts,selected=state["epoch"],proposal_count=len(proposals),
                 sha256=hashlib.sha256((folder/"best.pt").read_bytes()).hexdigest())
    (folder/"verification.json").write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary))


if __name__=="__main__":
    import kagglehub
    from train_characters import DATASET
    inspect(Path(kagglehub.dataset_download(DATASET)),Path("character_trial"))
