from scripts.train_characters import decode,prepare,pixels,CharacterReader
from PIL import Image
import torch


def test_repeated_letters_and_blank():
    assert decode([0,1,1,2,0,2,2,0],"ab")=="abb"


def test_character_training_preflight(tmp_path):
    for name,level in [("Training",11),("Validation",17),("Testing",33)]:
        folder=tmp_path/name
        folder.mkdir()
        (folder/"labels.csv").write_text("IMAGE,MEDICINE_NAME\n1.png,Sample\n2.png,Other\n")
        Image.new("RGB",(55,12),(level,0,0)).save(folder/"1.png")
        Image.new("RGB",(70,15),"white").save(folder/"2.png")
    sets,manifest=prepare(tmp_path)
    assert len(manifest)==2 and len(sets["Training"])==len(sets["Validation"])==1
    x=sets["Training"][0][0]
    model=CharacterReader("sample").eval()
    with torch.no_grad():
        assert model(x[None]).shape==(40,1,7)
