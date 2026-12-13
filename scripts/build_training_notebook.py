"""Bundle the actual training scripts into a self-contained Colab notebook."""

import gzip
import json
import base64
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
FILES=["scripts/audit_expanded_data.py", "scripts/train_medicine_ocr.py",
       "scripts/evaluate.py", "scripts/prepare_expanded_training.py",
       "scripts/train_expanded_ocr.py", "scripts/probe_ocr_training.py", "scripts/prepare_detector_data.py",
       "scripts/train_detector.py", "scripts/export_ocr_checkpoint.py",
       "prescription/artifacts.py", "prescription/reference.py", "prescription/__init__.py"]


def build():
    bundle={name:(ROOT/name).read_text(encoding="utf-8") for name in FILES}
    payload=base64.b64encode(gzip.compress(json.dumps(bundle).encode(),mtime=0)).decode()
    cells=[]
    def cell(kind,source):
        entry={"cell_type":kind,"metadata":{},"source":source.splitlines(keepends=True)}
        if kind=="code": entry.update(execution_count=None,outputs=[])
        cells.append(entry)
    cell("markdown", """# Prescription Reader — complete expanded training

This notebook bundles the project's real scripts; no upload of `.py` files or hidden notebook variables is needed.

1. Choose **Runtime → Change runtime type → T4 GPU**.
2. Run the setup, bundle and data cells in order.
3. Inspect the common-medicine coverage table. A zero for Dolo means there are no eligible labeled examples; a drug list alone does not teach handwriting.
4. Run OCR training. The complete encoder and decoder learn from eligible real images, with augmentation, validation selection and recovery checkpoints.
5. Optionally prepare and train the separate full-page detector.
6. Download the candidate. Do not replace the working website model until held-out real handwriting has been checked.

**Data:** [original medicine words](https://www.kaggle.com/datasets/mamun1113/doctors-handwritten-prescription-bd-dataset), [RxHandBD v1](https://zenodo.org/records/18478741), [200-page medicine-box data v2](https://data.mendeley.com/datasets/k62rfd23kz/2).

RxHandBD contains instructions and other medical text, not only medicines. The test report separates seen/unseen **verified medicine names** from seen/unseen **medical text**. Held-out medicine names and matching strength variants are excluded from training. Writer independence is unverified. Word training does not teach page detection. This English-script TrOCR model does not provide Bangla/Urdu OCR or generate medical information.
""")
    cell("code", """import torch
print('PyTorch:', torch.__version__)
print('CUDA available:', torch.cuda.is_available())
assert torch.cuda.is_available(), 'Select a T4 GPU runtime before continuing.'
print('GPU:', torch.cuda.get_device_name(0))
""")
    cell("code", """# Isolated training dependencies; keep Colab's UI packages separate.
import os, sys, subprocess
from pathlib import Path
TRAIN_ROOT=Path('/content/prescription_v2')
TRAIN_ROOT.mkdir(exist_ok=True)
ENV=Path('/content/.prescription_v2_env')
PYTHON=ENV/'bin/python'
RUN_ENV=dict(os.environ)
RUN_ENV.pop('PYTHONPATH',None)
RUN_ENV.pop('PYTHONHOME',None)
subprocess.run([sys.executable,'-m','venv','--without-pip',str(ENV)],check=True,env=RUN_ENV)
# Colab may omit ensurepip. Its existing pip can bootstrap the isolated interpreter.
subprocess.run([sys.executable,'-m','pip','--python',str(PYTHON),'install','--upgrade','pip'],check=True,env=RUN_ENV)
def run(*arguments):
    command=[str(PYTHON),'-I','-u',*map(str,arguments)]
    with subprocess.Popen(command,cwd=TRAIN_ROOT,env=RUN_ENV,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,text=True,bufsize=1) as process:
        for line in process.stdout:
            print(line,end='',flush=True)
        status=process.wait()
    if status:
        raise subprocess.CalledProcessError(status,command)
run('-m','pip','install','--upgrade','pip')
run('-m','pip','install','torch==2.8.0','--index-url','https://download.pytorch.org/whl/cu126')
run('-m','pip','install','transformers==4.57.3','accelerate>=1.1,<2','kagglehub>=0.4.3,<2',
    'Pillow>=10,<13','numpy>=1.26,<3','safetensors>=0.4.3','sentencepiece==0.2.1','protobuf>=4,<7','tqdm')
run('-m','pip','check')
run('-c',"import torch; print('Training GPU:',torch.cuda.get_device_name(0)); assert torch.cuda.is_available()")
""")
    cell("code", "# Restore the versioned project scripts bundled with this notebook.\nimport base64,gzip,json\nBUNDLE_PAYLOAD="+repr(payload)+"\nfor name,source in json.loads(gzip.decompress(base64.b64decode(BUNDLE_PAYLOAD))).items():\n    target=TRAIN_ROOT/name\n    target.parent.mkdir(parents=True,exist_ok=True)\n    target.write_text(source,encoding='utf-8')\nprint('Training scripts restored:',TRAIN_ROOT)\n")
    cell("code", """# Downloads labeled words, verifies the RxHandBD checksum, audits pixels,
# removes conflicts, and holds out whole medicine names.
run('scripts/prepare_expanded_training.py')
REPORT=json.loads((TRAIN_ROOT/'data/expanded/run_v2/data_report.json').read_text())
print('Split counts:',REPORT['counts'])
print('Name-held-out medicines:',REPORT['held_out_medicine_names'])
print('\\nCommon-name coverage: TRAIN / VALIDATION / TEST')
for name,counts in REPORT['common_medicine_coverage'].items():
    print(name,counts)
missing=[name for name,c in REPORT['common_medicine_coverage'].items() if c['train']==0]
print('\\nNeed real labeled handwriting for:',', '.join(missing) or 'No requested target is missing.')
print('Missing names are not claimed as trained. This is label coverage, not recognition performance.')
""")
    cell("code", """# Store checkpoints in Drive so they survive a runtime disconnect.
# Mounting may require your confirmation in Colab.
from google.colab import drive
try:
    drive.mount('/content/drive')
    CHECKPOINTS=Path('/content/drive/MyDrive/PrescriptionReader/expanded_ocr_v3')
except (ValueError,TimeoutError) as error:
    print('Drive connection failed:',error)
    CHECKPOINTS=TRAIN_ROOT/'outputs/expanded_ocr_v3'
    print('Checkpoints will be saved in this runtime. Download the model before deleting the runtime.')
CHECKPOINTS.parent.mkdir(parents=True,exist_ok=True)
print('Checkpoint directory:',CHECKPOINTS)
""")
    cell("code", """# Verify learning and free generation on disposable training-only samples.
run('scripts/probe_ocr_training.py','--manifest','data/expanded/run_v2/splits.json')
""")
    cell("code", """# Train up to 10 epochs, stopping after 3 without validation improvement.
# Re-running this cell resumes the last fully saved epoch, with optimizer/RNG state.
resume=['--resume'] if (CHECKPOINTS/'last_state.pt').is_file() else []
run('scripts/train_expanded_ocr.py','--manifest','data/expanded/run_v2/splits.json',
    '--output',CHECKPOINTS,'--epochs','10',*resume)
""")
    cell("markdown", """## Optional, separate page detector

The next cells download new full-page data with medicine-location boxes. They do not add word transcriptions. The importer checks the actual annotations and stops if they do not match the expected one-class schema. Medicine-region detection and word recognition must be evaluated independently.
""")
    cell("code", """# Optional: download/validate 200-page dataset, then inspect the actual counts.
run('scripts/prepare_detector_data.py')
""")
    cell("code", """# Optional: install the existing detector's optional library and train it.
run('-m','pip','install','ultralytics>=8.3,<9')
run('scripts/train_detector.py','--data','data/expanded/detector_v2/data.yaml',
    '--output',CHECKPOINTS/'medicine_detector.pt','--epochs','50','--device','0')
""")
    cell("code", """# Download the evaluated candidate or back up the best saved validation checkpoint.
from google.colab import files
archive=CHECKPOINTS/'expanded_ocr_candidate.zip'
if archive.is_file():
    print((CHECKPOINTS/'results.json').read_text())
else:
    run('scripts/export_ocr_checkpoint.py', CHECKPOINTS)
    archive=CHECKPOINTS/'expanded_ocr_validation_preview.zip'
    print('Validation preview. Held-out test results are pending.')
files.download(str(archive))
if (CHECKPOINTS/'medicine_detector.pt').is_file():
    files.download(str(CHECKPOINTS/'medicine_detector.pt'))
""")
    return {"nbformat":4,"nbformat_minor":5,"metadata":{"accelerator":"GPU",
             "kernelspec":{"display_name":"Python 3","language":"python","name":"python3"}},"cells":cells}


if __name__=="__main__":
    target=ROOT/'notebooks/train_expanded_complete.ipynb'
    target.write_text(json.dumps(build(),indent=2),encoding='utf-8')
    print(target)
