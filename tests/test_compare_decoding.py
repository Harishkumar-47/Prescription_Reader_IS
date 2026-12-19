from PIL import Image
from scripts.compare_decoding import report, samples


def test_probe_keeps_controls_and_development_groups_separate(tmp_path):
    (tmp_path/"answers.txt").write_text("01–04 practice\n01.png Example\n05.jpg Other\n09_layout.png layout")
    for name in ("01.png","05.jpg"):
        Image.new("RGB",(20,20)).save(tmp_path/name)
    rows=[dict(file=name,reference=ref,greedy="Example",beam3="Other",
               greedy_candidate=None,beam3_candidate="Wrong")
          for name,ref,_ in samples(tmp_path)]
    result=report(rows)
    assert result["page_crops_greedy"]["exact_match"]==1
    assert result["practice_greedy"]["exact_match"]==0
    assert result["practice_beam3"]["examples"]==1
    assert result["negative_beam3"]=={"examples":6,"candidates":6}
    assert result["negative_greedy"]["candidates"]==0
