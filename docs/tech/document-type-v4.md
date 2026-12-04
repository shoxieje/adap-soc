# DOC-1 v4 data and Colab preparation

Owners: M1 (document model/data), Lead (capture/package integration); M2 informed for admission contracts.

The 3 December preparation fixed the training typing gate and provided frozen development
data plus an independent test set. DOC-1/r03 completed 12 epochs on the connected T4 on 4 December under
`data/manifests/doc1-r03-plan.json`. Its weights, temperature and cutoff 0.902 remain frozen.
After the separate quality/routing holdout passed, r03/.902 was prepared as the worktree release
configuration; no deployment occurred. See the [quality v5 evidence](../../eval/results/quality-v5-2026-12-04.md). See the [r03 result](../../eval/results/doc1-r03-2026-12-04.md). Scope remains the project's own watermarked specimen front/back; every other
family is unsupported. Type recognition remains separate from authenticity.

## Typing fixes

`train_spoof.py` now iterates a module's children explicitly, removes an obsolete type ignore,
and supplies the ONNX exporter a tuple of inputs. These three changes preserve numerical
behavior. `make test-train` passes, including the existing frozen-block regression tests.

## Frozen data

| Partition | Images | Document groups | Front / back / other |
|---|---:|---:|---|
| Train | 2,572 | 652 | 720 / 720 / 1,132 |
| Validation | 656 | 176 | 180 / 180 / 296 |
| Independent test | 800 | 260 | 200 / 200 / 400 |

Development adds textured backgrounds, perspective changes, lighting changes, portrait/blank
balance, several unofficial non-ID layouts, and public mock documents. Edited supported
specimens keep their document-type label so they can still reach the forgery check.

The independent test contains 540 supported/non-ID simulated captures with fresh document
identities, reserved synthetic portraits, different background parameters/body fonts and JPEG
conditions; 60 deliberately blurred/glared/cropped quality challenges; 80 previously unused
public documents; and 120 IDNet CA documents from a family absent from development. The last
three quality profiles have a renderer-derived `quality=retake` label and must be evaluated
as quality-routing challenges, separately from classifier accuracy on usable captures.

All generated cards visibly carry `MẪU / SPECIMEN – SYNTHETIC`. Portrait presence and the
watermark occur across classes. No actual citizen identity documents are used. Public source
terms and attribution travel in `SOURCES.md` inside both packages. The new IDNet ALB/CA
subsets come from [IDNet part 1](https://zenodo.org/records/13854897), licensed CC0. Existing
DLC/SIDTD/FantasyID/IDNet sources use the frozen forgery manifest and their upstream terms.

These are prototype data. Supported-card captures are simulated, not actual recordings on
held-out phones. Known-family test samples use the same general specimen renderer; they are
not a generator-independent benchmark. Real-device generalization remains unestablished.

## Independence and integrity

The frozen manifests are `data/manifests/document-type-v4-development.csv`,
`document-type-v4-test.csv` and `document-type-v4.json`. The lineage catalogue
`document-type-v4-lineage.json` records the earlier DOC-1 exposure: 780 document groups,
357 portrait identifiers and 1,920 image hashes, with prior manifest digests.

- No document group, portrait identifier or exact image bytes cross partitions.
- DLC/SIDTD aliases share a canonical MIDV document identity.
- New test documents, portraits and raw-source hashes do not overlap earlier DOC-1 training
  or validation exposure. No test image had been scored at the data freeze. The later controlled r03 test is reported in [independent results](../../eval/results/doc1-r03-independent-test-2026-12-04.md).
- Every materialized image has a SHA-256. Both CSVs and archive files are pinned by hash.
- The training loader verifies the frozen development manifest and assets and rejects test
  records. The Colab package has no test images or test labels; its verifier rejects a test
  image directory. The test package is a separate `.sealed.zip`.

This audit uses provenance groups and exact hashes. It does not claim an exhaustive perceptual
near-duplicate audit or biometric identity verification of public synthetic portraits.

## Shared preprocessing and portable source

`type_features.prepare_input` is the server's existing card detection → straightening → resize
→ ImageNet normalization transform, factored into one module. Training and serving call it.
A regression test pins the existing server pixels exactly. Six development examples in the
package provide numerical preprocessing parity checks; the local extracted package has a
maximum absolute difference of 0.0.

The package includes only the trainer, shared feature/data helpers, pinned dependency list,
development images and attribution. Application wiring, `.env`, credentials, other model
weights and independent test images are excluded. Minimal package initializers avoid importing
the Python 3.14 web app in Colab's Python 3.13 runtime. The actual shared feature/trainer source
files retain their bytes and SHA-256 digests.

The trainer supports CUDA FP16 and saves ONNX plus trainable safetensors for future runs.
The old r02 artifact is inference-only ONNX, so the next candidate fine-tunes the ImageNet
backbone anew; r02 remains the comparison baseline. The r03 training/release workflow is described in [document classifier MLOps](document-classifier-mlops.md).

## Artifacts and commands

Images/downloads/archives stay ignored under `data/raw/`, `data/generated/` and `data/weights/`.
`data/generated/document-type-v4-colab/` contains:

- `document-type-v4-colab.zip`: development data + shared source, 273,555,875 bytes;
  SHA-256 `f4b99c3f1c0c8c0a0ff1980621e111158bdf4e310ae49d3cce7ce00317988c1c`.
- `document-type-v4-test.sealed.zip`: 800 independent test images, 88,848,505 bytes;
  SHA-256 `d1963d88305854bac0d5955fa787f1350025d7fc27c63b61a05ba796b0af7929`.
- `checksums.json`: archive sizes, hashes and source-file digests.

The preparation notebook backup is `notebooks/document_classifier_colab.ipynb`; the training
workflow is `notebooks/document_classifier_r03_colab.ipynb`. Both have no
outputs or credentials. The connected scratchpad cannot save itself, so preserve this backup.
The upload cell must be started manually in the browser: Colab's interactive widget is disabled
when its execution is initiated through the MCP API. All subsequent runtime checks use visible
notebook cells through MCP.

```bash
uv run --directory backend python ../data/download/document_type.py
uv run --directory backend python ../data/build_document_type.py \
  --out ../data/generated/document-type-v4 \
  --source-root '/path/to/existing/project/data'
uv run --directory backend python ../data/package_document_type.py \
  --data-root ../data/generated/document-type-v4 \
  --out ../data/generated/document-type-v4-colab
```

Generators, frozen manifests, run folders and archives refuse overwrites. Use a new data/run
version for a new experiment. The frozen image hashes are authoritative; regeneration also
depends on the platform's fonts and image-library versions.

## Colab and release protocol

The user selected the runtime. Preflight confirmed Tesla T4, 14.56 GiB GPU memory, Python
3.13.16, torch 2.14.1+cu130 and torchvision 0.29.1+cu130. Standard RAM is sufficient for the
preparation. Keep the CUDA-enabled torch packages and install the pinned pixel/export
requirements in the notebook. Subprocesses use the packaged source and freshly installed
libraries, independently of notebook import caches.

After uploading development only: verify archive/source/asset hashes, extract safely, run the
six preprocessing parity cases, then run `--dry-run --batch 32`. A dry run loads a random
backbone and checks one forward batch with **zero optimizer steps**; it is not fine-tuning.
Local preparation passed at batch 8 on MPS. The connected T4 also passed at batch 32,
producing `[32, 3]` on CUDA with zero optimizer steps. The transferred archive and
source hashes match; six Colab preprocessing cases match the local arrays exactly
(maximum absolute difference 0.0). Neither the test archive nor test images are present
in the runtime. The verified record is
[`eval/results/doc1-v4-preparation-2026-12-03.json`](../../eval/results/doc1-v4-preparation-2026-12-03.json).

For the subsequent candidate, use batch 32, an initial budget of 12 epochs, the frozen
training partition, and validation-only epoch/temperature/confidence selection. Preserve the
minimum confidence rule and report coverage as well as confident errors; do not force a
non-abstaining result. Never select anything on the independent test. Preserve grouped
bootstrap uncertainty by document, not by correlated capture row.

After freezing and reviewing the model/threshold: use a controlled L1 evaluation on the sealed
test once, under D-038's active-model and logged test-read rules. Report class confusion,
unsupported false support, wrong-side errors, abstention and separate quality-routing failures
by cohort. Every weak result and miss is retained. A test used to make fixes becomes development
data and needs a fresh holdout. There is no automatic promotion, activation or account decision.

## Controlled r03 test

The frozen r03 model and cutoff 0.902 were measured once on all 800 test images on 4 December. The [independent report](../../eval/results/doc1-r03-independent-test-2026-12-04.md) retains all misses and quality-routing failures. The classifier scored 733/740 on nominal usable captures with zero confident errors; the quality gate retook 623/740, so promotion is on hold. Frozen manifest fields such as `test_never_scored` describe the dataset at creation; current access is recorded in the test-read log and evaluation artifacts. Any fixes informed by this opened holdout require a new independent set.
