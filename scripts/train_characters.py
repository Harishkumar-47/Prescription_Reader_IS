"""Character CTC development experiment on Kaggle BD v1. No final test scoring."""
import csv
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from torch import nn
from PIL import Image, ImageOps

DATASET = "mamun1113/doctors-handwritten-prescription-bd-dataset/versions/1"
SEED = 47


def prepare(root):
    groups = defaultdict(list)
    for split in ("Training", "Validation", "Testing"):
        table, = [f for f in root.rglob("*.csv") if split in f.parts]
        images = {p.name:p for p in table.parent.rglob("*.png")}
        for row in csv.DictReader(table.open(encoding="utf-8-sig")):
            path = images[row["IMAGE"].strip()]
            name = row["MEDICINE_NAME"].strip().lower()
            with Image.open(path) as src:
                rgba = src.convert("RGBA")
                im = Image.alpha_composite(Image.new("RGBA",src.size,"white"),rgba).convert("L")
            digest = hashlib.sha256(str(im.size).encode()+im.tobytes()).hexdigest()
            groups[digest].append((split,name,path,im))
    sets = {"Training":[], "Validation":[]}
    manifest = []
    for key, rows in groups.items():
        if any(r[0]=="Testing" for r in rows) or len({r[1] for r in rows})!=1:
            continue
        split,name,path,im = max(rows,key=lambda r:r[0]=="Validation")
        if not name:
            raise ValueError("Blank label")
        sets[split].append((pixels(im),name))
        manifest.append([split,name,str(path.relative_to(root)),key,hashlib.sha256(path.read_bytes()).hexdigest()])
    return sets,manifest


def pixels(im):
    im=ImageOps.autocontrast(im.convert("L")).resize((160,32))
    return 1-torch.tensor(np.array(im),dtype=torch.float32).unsqueeze(0)/255


class CharacterReader(nn.Module):
    def __init__(self,alphabet):
        super().__init__()
        layers=[]
        prev=1
        for width,pool in [(16,2),(32,2),(48,(2,1)),(64,(2,1))]:
            layers.extend([nn.Conv2d(prev,width,3,padding=1,bias=False),
                           nn.BatchNorm2d(width),nn.ReLU(),nn.MaxPool2d(pool)])
            prev=width
        self.conv=nn.Sequential(*layers)
        self.context=nn.GRU(128,64,bidirectional=True)
        self.head=nn.Linear(128,len(alphabet)+1)

    def forward(self,x):
        features=self.conv(x).flatten(1,2).permute(2,0,1)
        return self.head(self.context(features)[0]).log_softmax(-1)


def decode(ids,alphabet):
    return "".join(alphabet[k-1] for i,k in enumerate(ids) if k and (not i or k!=ids[i-1]))


def train(root,folder,epochs=12,resume=False):
    torch.manual_seed(SEED)
    random.seed(SEED)
    torch.set_num_threads(2)
    device="cuda" if torch.cuda.is_available() else "cpu"
    sets,manifest=prepare(root)
    trainset,valid=sets["Training"],sets["Validation"]
    alphabet="".join(sorted(set("".join(n for _,n in trainset))))
    print(device,len(trainset),len(valid),alphabet,flush=True)
    model=CharacterReader(alphabet).to(device)
    opt=torch.optim.AdamW(model.parameters(),lr=.003)
    lossfn=nn.CTCLoss(blank=0)
    folder.mkdir(exist_ok=True,parents=True)
    meta=dict(dataset=DATASET,seed=SEED,alphabet=alphabet,manifest=manifest)
    history=[]
    start=1
    if resume:
        if json.loads((folder/"manifest.json").read_text())!=meta:
            raise ValueError("Changed character corpus")
        saved=torch.load(folder/"latest.pt",weights_only=True,map_location="cpu")
        model.load_state_dict(saved["model"])
        opt.load_state_dict(saved["optimizer"])
        history=saved["history"]
        start=saved["epoch"]+1
        # Recreate all prior in-place shuffles from the recorded initial seed.
        for _ in range(start-1):
            random.shuffle(trainset)
        random.setstate(saved["rng"])
        torch.set_rng_state(saved["torch_rng"])
    elif (folder/"latest.pt").exists():
        raise ValueError("Use resume=True or a new output directory")
    else:
        (folder/"manifest.json").write_text(json.dumps(meta))
    best=max((m["validation_correct"] for m in history),default=-1)
    for epoch in range(start,epochs+1):
        model.train()
        random.shuffle(trainset)
        for i in range(0,len(trainset),48):
            batch=trainset[i:i+48]
            x=torch.stack([im for im,_ in batch]).to(device)
            y=torch.tensor([alphabet.index(c)+1 for _,n in batch for c in n])
            lengths=torch.tensor([len(n) for _,n in batch])
            opt.zero_grad()
            logits=model(x)
            loss=lossfn(logits,y,torch.full_like(lengths,len(logits)),lengths)
            if not torch.isfinite(loss):
                raise ValueError("Invalid character alignment")
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(),5.)
            opt.step()
        model.eval()
        guesses=[]
        with torch.no_grad():
            for i in range(0,len(valid),48):
                inputs=torch.stack([im for im,_ in valid[i:i+48]]).to(device)
                guesses.extend(decode(ids,alphabet) for ids in model(inputs).argmax(-1).T.tolist())
        correct=sum(n==g for (_,n),g in zip(valid,guesses))
        history.append(dict(epoch=epoch,validation_correct=correct,total=len(valid)))
        print(history[-1],flush=True)
        if correct>best:
            best=correct
            torch.save(dict(model=model.state_dict(),epoch=epoch,alphabet=alphabet),folder/"candidate.pt")
            (folder/"candidate.pt").replace(folder/"best.pt")
        torch.save(dict(model=model.state_dict(),optimizer=opt.state_dict(),epoch=epoch,
                        rng=random.getstate(),torch_rng=torch.get_rng_state(),history=history),folder/"tmp.pt")
        (folder/"tmp.pt").replace(folder/"latest.pt")
        (folder/"history.json").write_text(json.dumps(history))
    state=torch.load(folder/"best.pt",map_location="cpu",weights_only=True)
    restored=CharacterReader(alphabet)
    restored.load_state_dict(state["model"])
    restored.eval()
    with torch.inference_mode():
        assert torch.isfinite(restored(valid[0][0][None])).all()
    print("selected",state["epoch"],hashlib.sha256((folder/"best.pt").read_bytes()).hexdigest())


if __name__=="__main__":
    import kagglehub
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--epochs",type=int,default=12)
    parser.add_argument("--resume",action="store_true")
    args=parser.parse_args()
    train(Path(kagglehub.dataset_download(DATASET)),Path("character_trial"),args.epochs,args.resume)
