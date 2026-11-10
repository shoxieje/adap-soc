## What and why

<!-- One or two sentences. Link the action-tracker item or decision (D-0xx) it implements. -->

## Slice

<!-- Lead / M1 / M2 / M3 / M4 (docs/team/raci.md). Touching another slice? Name its owner as reviewer. -->

## How it was checked

<!-- Paste the tail of `make check`. Add any eval run (experiment-log row) or screenshot. -->

## Checklist

- [ ] `make check` passes locally
- [ ] No change to `backend/ekyc/contracts/` or the import-linter contracts, or the Lead approved it (link)
- [ ] No change to `thresholds.yaml`, or the new values were chosen on a validation split (experiment-log row)
- [ ] No real personal data, datasets, model weights or secrets in the diff
- [ ] Synthetic CCCD images, if any, carry the "MẪU / SPECIMEN – SYNTHETIC" watermark
- [ ] Logs updated where needed: decision log, experiment log, change log (on deploy)
- [ ] Commits and this description name only the human authors
