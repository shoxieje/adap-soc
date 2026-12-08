# Production benchmark - Agentic KYC/AML

Run PROD-BENCH-2026-12-05 | FINAL | 2026-12-05 07:35 +07:00

**Release verdict: NOT READY FOR FULL BENCHMARK SIGN-OFF.**

## Executive assessment

Release verdict: NOT READY FOR FULL BENCHMARK SIGN-OFF. The deployed stack passes the implemented functional checks, while assistant quality gates, live-agent availability and complete accuracy coverage remain unresolved.

Primary quality finding: at its fixed serving cutoff, forgery flags 26.04% of genuine validation images (whole-document 95% CI 21.15%-31.21%). AML validation recall is 61.20% (53.10%-68.37%) at FAR 0.100% (0.088%-0.110%), but unpatterned laundering recall is only 6.07% (3.52%-9.46%). These are validation results, not independent test guarantees.

The production deployment was measured on its actual two-vCPU ARM64 EC2 host. Model accuracy and repository verification ran locally and are identified separately. The 24-profile cohorts are development probes without an independent expected-outcome ledger; their approval/review counts are operational results, not accuracy estimates.

On raw Vietnamese validation identities, face FRR was 16.38% [13.61%, 19.45%]. Duplicate-face recall at or above the review band was 73.50% [65.13%, 81.31%]; the strict fail line alone caught 14.53% [8.33%, 21.43%]. Gallery size, image selection and possible scraped-label noise limit interpretation; these results do not establish actual card/selfie performance.

Gemini 3.1 Flash-Lite returned HTTP 402 RESOURCE_EXHAUSTED after the prepaid balance was depleted. Earlier reviewer-assistant requests reached the live model. Later planner/investigator attempts used deterministic fallback. Those outcomes are not counted as successful live-agent evaluation.

Thresholds, serving pins, prompts and production configuration were held fixed. The benchmark did not issue reviewer verdicts, lock accounts, reset the deployment database, train models or publish a new release.

## Coverage and limits

All supported runnable checks were inventoried. A missing harness or input is a gap, never a passing result. This report does not certify regulatory compliance, production security, actual-device accuracy or a full final checkpoint.

| Area | Evidence in this run | Status / limit |
| --- | --- | --- |
| Capture / document admission | Production canaries; 656 validation labels; UI recovery tests | Measured; synthetic/development scope |
| OCR | 100 fresh own-layout synthetic cards; 6 known fields | Measured; real capture/MIDV evaluation absent |
| CCCD rules / blacklist / attempts | Full unit/safety suites + real synthetic cohorts | Functional coverage; no independent population benchmark |
| Forgery / recapture | 4,575 existing validation images; frozen thresholds | Validation only; grouped intervals |
| Face match / duplicate face | Identity-disjoint LFW and pinned Vietnamese validation; frozen cutoffs | Public-figure data; not actual card/selfie sessions |
| Passive liveness / deepfake | Existing golden validation; served models + MiniFASNet | Public image benchmark; actual-device clip study absent |
| AML / T1 / graph / SHAP | Full production replay; validation L1 and drift | Runtime + validation; sealed test accuracy not opened |
| Onboarding planner / explanation | Production on/off pairs; local schema/fallback checks | Live portion blocked by Gemini credits |
| Investigator / finance tools | 200 seeded distinct IBM validation alerts | Provenance measured; live wording blocked |
| Reviewer assistant | 281 development cases + frozen aggregate holdout | Live provider exercised; multiple quality gates failed |
| Auth / idempotency / audit | 199 integration tests; production probes and chain verify | Measured implemented coverage |
| Frontend / HTTPS / operations | Nine staff pages; mobile/desktop login; 10 browser contexts | Smoke/performance; no full camera/device certification |
| Backup / restore | Controlled snapshot to isolated local PostgreSQL | Measured |
| Offline fraud / extra graph sets | PaySim #11, IEEE-CIS #11b, Elliptic #12b | No executable release benchmark/data available |
| Final L2 / B3 / leave-one-check-out | 500-case legacy wiring input has no captures | Strict 500-case capture-backed L2 and full ablations incomplete |
| Cold start / saturation / availability | Warm bounded load on the existing live host | No production restart, destructive failover or capacity ceiling test |

## Frozen deployment and provenance

Production source: e5e2bb84d50292929e6c1b0902059d74335979b5. Runtime image: sha256:b27c1e67c6ce8e327bab478fb9aa55262e8b7462318c0cd59aeaa3d5de2b253b.

Host: AWS r6g.large (i-06e3202a7cf615e00), ap-southeast-2, Ubuntu 24.04.5 LTS, Linux ARM64, two Neoverse-N1 vCPUs. IMDSv2 confirmed the instance identity and type. The 279 Python/configuration/prompt/README file hashes under app and ekyc in the deployed image exactly match the local benchmark checkout. Compose services: backend, worker-checks, worker-monitor, PostgreSQL/pgvector, CPU Triton and Cloudflare Tunnel. App/checks share host CPUs 0-1. LLM provider in the public production processes remained disabled; the live EC2 benchmark used a separate process with ephemeral credentials.

Model-registry SHA-256: b8342520da5c97bb4fcd2ee3c60b177e399d1a84b3ab4b6b4a72cf5edd06c4f1. Threshold-file SHA-256: b3afbd6dc466532e5f944b694077a3bbbd54cf79a0d69171f55aea0c88be8bb2.

Active versions: DOC-1/r03 (confidence 0.902), FRG-1/r03, LIVE-1/r02, InsightFace buffalo_l, MiniFASNet v2, CommunityForensics vit-s-384, OCR ppocrv3-viesvtr-v7, AML-1/r04. DOC-1/r03, all thresholds and model hashes were not changed during measurement.

## Production onboarding and queue performance

Both cohorts submit 24 synthetic dossiers to the real API and checks worker. The first runs alone; the second overlaps the full AML replay on the two shared CPUs. Each batch also verifies six authenticated multipart upload canaries and idempotent retry.

Queue time is reconstructed as first recorded check completion minus its own latency, minus session creation. Worker span is first check start to final check completion, including dispatch gaps. Enqueue-to-last-check excludes final policy persistence and HTTP polling. Cohort wall time also includes setup and canaries. These populations and clocks are not interchangeable.

Input errors such as MULTIPLE_FACES_ON_CARD and IDENTITY_FIELDS_UNREADABLE are reported separately from unexpected check crashes. Synthetic profiles can be reviewed safely even with documented input limitations.

| Workload | Cases | Checks | Wall s | Final states |
| --- | --- | --- | --- | --- |
| onboarding-alone | 24 | 288 | 387.70 | {'approved': 4, 'in_review': 20} |
| onboarding-concurrent | 24 | 288 | 417.00 | {'approved': 4, 'in_review': 20} |

## Queue and worker timing summary

Times are seconds, shown as p50 / p95. Enqueue-to-check ends at the final recorded check, before final decision persistence and client polling.

| Workload | Queue p50 / p95 | Worker p50 / p95 | Enqueue-to-check p50 / p95 |
| --- | --- | --- | --- |
| onboarding-alone | 183.70 / 348.09 | 15.91 / 16.40 | 199.88 / 364.11 |
| onboarding-concurrent | 211.79 / 377.12 | 16.13 / 26.23 | 228.04 / 393.24 |

## Production check latency

Latencies below are each check's recorded duration, not upload response time or whole-applicant completion time. Parallel checks may overlap; summing their durations overstates elapsed time.

| Workload | Check | n | p50 ms | p95 ms |
| --- | --- | --- | --- | --- |
| onboarding-alone | attempt_pattern | 24 | 6.00 | 8.85 |
| onboarding-alone | blacklist | 24 | 0.00 | 0.00 |
| onboarding-alone | capture_quality | 24 | 249.00 | 298.15 |
| onboarding-alone | cccd_rules | 24 | 0.00 | 0.00 |
| onboarding-alone | deepfake | 24 | 14,233.50 | 14,689.75 |
| onboarding-alone | document_type | 24 | 288.50 | 305.25 |
| onboarding-alone | duplicate_face | 24 | 677.00 | 687.85 |
| onboarding-alone | face_match | 24 | 5,855.00 | 6,153.85 |
| onboarding-alone | forgery | 24 | 2,030.50 | 2,206.70 |
| onboarding-alone | liveness | 24 | 14,368.50 | 14,938.80 |
| onboarding-alone | ocr | 24 | 11,121.00 | 12,151.50 |
| onboarding-alone | quality_gate | 24 | 192.00 | 202.80 |
| onboarding-concurrent | attempt_pattern | 24 | 6.00 | 7.00 |
| onboarding-concurrent | blacklist | 24 | 0.00 | 0.00 |
| onboarding-concurrent | capture_quality | 24 | 246.00 | 273.55 |
| onboarding-concurrent | cccd_rules | 24 | 0.00 | 0.00 |
| onboarding-concurrent | deepfake | 24 | 14,275.00 | 24,651.65 |
| onboarding-concurrent | document_type | 24 | 288.00 | 299.85 |
| onboarding-concurrent | duplicate_face | 24 | 679.00 | 719.85 |
| onboarding-concurrent | face_match | 24 | 5,567.50 | 6,234.75 |
| onboarding-concurrent | forgery | 24 | 2,031.50 | 3,734.75 |
| onboarding-concurrent | liveness | 24 | 14,668.50 | 23,866.90 |
| onboarding-concurrent | ocr | 24 | 11,345.50 | 19,794.05 |
| onboarding-concurrent | quality_gate | 24 | 193.00 | 205.55 |

## CPU Triton inference performance

Forty fixed seeded tensor requests per model/shape and concurrency level, through the checks' own pinned inference path. One first request warms each row and is excluded. This is a tensor microbenchmark, not a model-accuracy evaluation or an end-to-end request benchmark. The live service was not restarted, so true cold-load behavior is unmeasured.

Concurrency 4 can increase queue latency without increasing throughput when a single model instance and the two shared CPUs are saturated. Two SCRFD input shapes are listed; the table covers ten shapes across nine pinned ONNX model files.

| Model / shape | Clients | p50 ms | p95 ms | requests/s |
| --- | --- | --- | --- | --- |
| DOC-1 type (#13) | 1 | 87.9 | 90.1 | 11.3 |
| DOC-1 type (#13) | 4 | 344.5 | 366.4 | 11.5 |
| SCRFD det 640 (#5) | 1 | 935.0 | 971.6 | 1.1 |
| SCRFD det 640 (#5) | 4 | 3697.9 | 3754.9 | 1.1 |
| SCRFD det 320 (#6, #9) | 1 | 233.1 | 239.3 | 4.3 |
| SCRFD det 320 (#6, #9) | 4 | 926.6 | 973.6 | 4.3 |
| ArcFace embed (#5, #9) | 1 | 424.3 | 433.9 | 2.3 |
| ArcFace embed (#5, #9) | 4 | 1698.0 | 1715.1 | 2.4 |
| FRG-1 forgery (#4) | 1 | 414.9 | 436.6 | 2.4 |
| FRG-1 forgery (#4) | 4 | 1606.8 | 1633.6 | 2.5 |
| LIVE-1 spoof (#6) | 1 | 65.9 | 66.1 | 15.2 |
| LIVE-1 spoof (#6) | 4 | 257.6 | 272.6 | 15.4 |
| MiniFASNet (L1 only) | 1 | 5.9 | 6.1 | 166.3 |
| MiniFASNet (L1 only) | 4 | 21.7 | 22.5 | 181.5 |
| CommFor deepfake (#7) | 1 | 1049.8 | 1062.2 | 0.9 |
| CommFor deepfake (#7) | 4 | 4204.2 | 4229.4 | 1.0 |
| OCR det 960 (#2) | 1 | 341.9 | 354.2 | 2.9 |
| OCR det 960 (#2) | 4 | 1302.9 | 1327.2 | 3.1 |
| OCR rec line (#2) | 1 | 246.4 | 252.2 | 4.0 |
| OCR rec line (#2) | 4 | 981.0 | 999.9 | 4.1 |

## Production AML replay

Compare the warm-alone baseline with the concurrent replay: both use a populated prepared-data cache. The initial standalone run includes a cache miss and cannot isolate contention by itself. The post-run warm baseline is taken after other benchmark API writes finish.

The complete configured test window is replayed in memory through the deployed AML model, graph/velocity features, TreeSHAP, deterministic T1 and alert creation. The application path drops labels. Dry-run stores no new alerts or reviewer decisions. These runs measure runtime and alert production, not held-out precision or recall.

| Workload | Windows | Alerts | CHECK_ERROR | Wall s | Data cache | Model |
| --- | --- | --- | --- | --- | --- | --- |
| aml-replay-alone | 2 | 4658 | 0 | 118.06 | miss | aml-1/r04 |
| aml-replay-warm-alone | 2 | 4658 | 0 | 63.60 | hit | aml-1/r04 |
| aml-replay-concurrent | 2 | 4658 | 0 | 72.18 | hit | aml-1/r04 |

## Sampled production resources

Maximum sampled aggregate container memory: 5,375.78 MiB. Samples are approximately every four seconds and can miss short peaks. Container CPU percentages use one CPU as 100%; the host has two CPUs. Per-container maxima need not occur simultaneously.

The sampler observes shared-host activity throughout the run. These are sampled observations, not a guaranteed memory ceiling or a proven maximum supported applicant rate.

| Container | Maximum sampled MiB | Maximum sampled CPU % |
| --- | --- | --- |
| backend-1 | 402.70 | 134.50 |
| cloudflared-1 | 22.57 | 3.55 |
| db-1 | 143.40 | 9.08 |
| triton-1 | 1,252.35 | 197.38 |
| worker-checks-1 | 729.40 | 89.11 |
| worker-monitor-1 | 3,207.17 | 101.15 |

## Document classification and OCR accuracy

DOC-1 uses all 656 existing development validation captures, not its opened independent test. Classification and admission are distinct: confidence is not correctness; a quality gate can block an otherwise confident label. All demo front/back captures tested by the development runner were ready.

OCR uses 100 newly rendered, visibly watermarked synthetic specimens, no portrait, seeded independently of tuning. Six ground-truth fields are generated before inference; raw values are never logged. Full-name comparison is Unicode-normalized and case-insensitive; CER uses edit distance. This says little about unfamiliar layouts, actual phone sessions or MIDV-500.

All six OCR fields matched on 90/100 cards.

The classifier label agreement is descriptive validation evidence; its 95% interval uses 1,000 whole-document resamples across 176 document groups. No new independent document holdout was constructed or claimed; validation was already used in model selection. OCR exact-rate Wilson intervals are included below; the synthetic cases are template variants.

| Evaluation | n | Observed result | Limit |
| --- | --- | --- | --- |
| DOC-1/r03 validation | 656 | 653/656 labels match; 95% CI [98.84%, 100.00%] | 3 front-to-back errors; no model errors; clustered development images |
| OCR synthetic: id_number | 100 | 100/100 exact; 0.00% CER | Fresh own-layout synthetic rendering only |
| OCR synthetic: full_name | 100 | 91/100 exact; 0.71% CER | Fresh own-layout synthetic rendering only |
| OCR synthetic: dob | 100 | 100/100 exact; 0.00% CER | Fresh own-layout synthetic rendering only |
| OCR synthetic: sex | 100 | 100/100 exact; 0.00% CER | Fresh own-layout synthetic rendering only |
| OCR synthetic: place_of_origin | 100 | 99/100 exact; 1.00% CER | Fresh own-layout synthetic rendering only |
| OCR synthetic: expiry_date | 100 | 100/100 exact; 0.00% CER | Fresh own-layout synthetic rendering only |

## OCR exact-field intervals

| Field | Correct / total | Exact rate [Wilson 95%] |
| --- | --- | --- |
| id_number | 100/100 | 100.00% [96.30%, 100.00%] |
| full_name | 91/100 | 91.00% [83.77%, 95.19%] |
| dob | 100/100 | 100.00% [96.30%, 100.00%] |
| sex | 100/100 | 100.00% [96.30%, 100.00%] |
| place_of_origin | 99/100 | 99.00% [94.55%, 99.82%] |
| expiry_date | 100/100 | 100.00% [96.30%, 100.00%] |

## Forgery, liveness, deepfake and face validation

Operating thresholds are the existing serving values. No cutoff is selected from the measured validation rows. APCER is attack acceptance; BPCER is bona-fide rejection. For face matching, FAR is impostor acceptance and FRR is genuine rejection. Duplicate recall and false flags use a fixed enrolled gallery.

Rate intervals are 95% percentile intervals from 1,000 seeded resamples. Forgery uses whole-document groups; face/duplicate uses the benchmark's identity/pair groups. Golden spoof data lacks subject IDs, so image resampling cannot establish identity-independent uncertainty. AUC is a descriptive point estimate, with no interval claimed.

Face-pair and gallery rates are conditional on successful face detection: 20 of 4,486 Vietnamese validation images had no detected face and are counted separately. Public-figure label noise and multi-person photos can affect the raw identity metrics; no validation labels were cleaned or thresholds tuned to improve these headline results.

These are existing development/validation sets. The original Vietnamese face-data link was broken. The repository download script recovered its pinned public archive into a private benchmark directory, verified its SHA-256, and matched all 224 frozen identity assignments; the shared link was left untouched. Validation uses 117 held-out identities. Neither LFW nor the Vietnamese public-figure set is an actual card-versus-selfie field study. Passive images do not validate the active motion/flash liveness path on phones. Deepfake is report-only by policy.

Read errors, exclusions and requested row counts are retained in the JSON evidence. Missing inputs are not silently replaced with scores. An initial deepfake pass excluded 52 real images because the Vietnamese data link was broken. The full 928-image cohort was rescored after recovery, with every source byte checked against the golden manifest. The initial failed reads remain in the evidence. Performance on this easy synthetic-generator cohort is not general deepfake reliability. A percentile bootstrap of a zero-error sample has degenerate bounds; finite-sample Wilson bounds are shown separately.

| Evaluation | Scored n | Frozen cutoff | Primary [95% CI] | Secondary [95% CI] | AUC point |
| --- | --- | --- | --- | --- | --- |
| FRG-1/r03 serving threshold | 4575 | 0.289200 | APCER 5.09% [3.82%, 6.62%] | BPCER 26.04% [21.15%, 31.21%] | 0.95037 |
| FRG-1/r03 hard threshold | 4575 | 0.998800 | APCER 47.61% [43.79%, 52.03%] | BPCER 0.88% [0.07%, 1.93%] | 0.95037 |
| LIVE-1/r02 | 2282 | 0.818700 | APCER 7.06% [5.86%, 8.32%] | BPCER 6.33% [4.60%, 8.20%] | 0.96233 |
| MiniFASNet default 0.5 | 2282 | 0.500000 | APCER 41.21% [38.56%, 43.48%] | BPCER 14.82% [12.09%, 17.55%] | 0.80048 |
| CommunityForensics report-only | 928 | 0.500000 | APCER 0.00% [0.00%, 0.00%] | BPCER 0.13% [0.00%, 0.38%] | 1.00000 |
| Vietnamese face match, deployed cutoff | 102326 | 0.292500 | FAR 0.14% [0.12%, 0.17%] | FRR 16.38% [13.61%, 19.45%] | 0.95918 |
| Vietnamese duplicate, deployed cutoff | 234 | 0.604600 | Fail-line recall 14.53% [8.33%, 21.43%] | New false flags 0.85% [0.00%, 2.75%] | 0.92600 |
| LFW face match, deployed cutoff | 102358 | 0.292500 | FAR 0.00% [0.00%, 0.01%] | FRR 0.13% [0.00%, 0.29%] | 1.00000 |
| LFW duplicate, deployed cutoff | 1857 | 0.604600 | Fail-line recall 81.73% [77.88%, 85.29%] | New false flags 0.07% [0.00%, 0.27%] | 0.99925 |

## Deepfake boundary-rate uncertainty

The attack-detection component has no observed misses, so its empirical percentile bootstrap is degenerate. Wilson bounds retain finite-sample uncertainty. The full recovered cohort of 928 images is used.

| Rate | Observed | Wilson 95% |
| --- | --- | --- |
| Synthetic-generator detection | 141/141 | 100.00% [97.35%, 100.00%] |
| Real-image false flags | 1/787 | 0.13% [0.02%, 0.72%] |

## Forgery performance by source

The same serving crop and frozen threshold are applied to every source. These source-level rates expose variation hidden by the aggregate.

| Source | n | Cutoff | APCER [95% CI] | BPCER [95% CI] | AUC point |
| --- | --- | --- | --- | --- | --- |
| dlc | 1590 | 0.289200 | APCER 1.81% [0.08%, 4.16%] | BPCER 49.06% [30.69%, 64.36%] | 0.92682 |
| fantasyid | 603 | 0.289200 | APCER 0.93% [0.22%, 2.04%] | BPCER 18.39% [11.11%, 26.35%] | 0.98601 |
| idnet | 467 | 0.289200 | APCER 20.41% [15.77%, 25.70%] | BPCER 6.76% [3.77%, 10.33%] | 0.92910 |
| sidtd | 885 | 0.289200 | APCER 0.22% [0.00%, 0.72%] | BPCER 44.14% [40.69%, 47.82%] | 0.93616 |
| synth | 870 | 0.289200 | APCER 17.01% [13.33%, 20.70%] | BPCER 3.91% [2.30%, 5.98%] | 0.91763 |

## Duplicate-face review-band coverage

The main duplicate rows measure only the strict fail line 0.6046. Scores in [0.3751, 0.6046) are already grey and require review. The table below counts all duplicates at or above the review line, and all new applicants similarly escalated. This is component routing, not a full-case policy outcome.

| Set / gallery | n | Review cutoff | Duplicate caught [95% CI] | New escalated [95% CI] | AUC point |
| --- | --- | --- | --- | --- | --- |
| LFW / 1441 | 1857 | 0.375100 | Review-or-fail recall 99.28% [98.39%, 100.00%] | New false flags 0.28% [0.07%, 0.56%] | 0.99925 |
| Vietnamese / 117 | 234 | 0.375100 | Review-or-fail recall 73.50% [65.13%, 81.31%] | New false flags 1.71% [0.00%, 4.59%] | 0.92600 |

## Validation cohort accounting

Missing-image reads in the first deepfake pass were resolved with checksum-verified source recovery. No-face exclusions are disclosed separately from image-read errors. Local model timings are diagnostic because validation jobs shared the Mac.

| Evaluation | Images | Read errors / no face | Protocol / accounting |
| --- | --- | --- | --- |
| Forgery | 4575 | 0 | Single-image serving crop; whole-document groups |
| Person golden | 3210 | 0 after recovery | 2,282 liveness images + 928 deepfake images; one liveness face not detected |
| LFW | 3133 | 0 | Detected-image metrics; gallery 1441 |
| Vietnamese | 4486 | 20 | Detected-image metrics; gallery 117 |

## AML validation benchmark

The active AML-1/r04 is compared with velocity-rules B1 on the fixed validation part. There is no retraining and no test-accuracy unsealing. Account-group bootstrap intervals use 1,000 draws. Full metrics and per-pattern limitations are in the linked AML report.

See eval/reports/prod-benchmark-2026-12-05/aml-val/report.md for the complete model-versus-B1 table.

## AML interpretation and limitations

The model, early stopping and T1 cutoff were selected on this validation set. The reported 0.1% FAR is therefore a validation operating point, not a new independent performance guarantee.

Unpatterned laundering is a material weakness: recall is 6.07% [3.52%, 9.46%] over 379 laundering transactions. Patterned cases perform much better. The synthetic generator and ACH/payment-format feature can make scores look stronger than behavior transfers to real data.

B1 velocity rules are inputs to the model as well as a baseline. Account-group intervals may understate dependence across an entire laundering pattern. A prior vocabulary investigation printed validation/test label counts by payment format; this historical exposure is disclosed by the owning L1 report and is not a new holdout opening in this run.

The AML run id has a dirty suffix because the generated output directory was untracked. Application-source parity was independently verified: all 279 compared deployed-image source/configuration/prompt files match the benchmark checkout. No serving code or weights were edited.

## AML data and run manifest

| Mục | Giá trị |
| --- | --- |
| Dữ liệu | IBM AML HI-Small (AMLworld), HI-Small_Trans.csv, 475.664.283 byte |
| Cách chia | `ibmaml-hismall-split v1` (`ibmaml-hismall-split-v1.json`, sha256 `b0e5263f191a6bec…`) |
| Phần dùng | val: 2022-09-07T00:00:00 đến 2022-09-09T00:00:00 (không gồm), 965.524 giao dịch, 1.036 rửa tiền, 129.689 tài khoản gửi |
| Mô hình | `aml-1/r04`, sha256 `69eaeb75c28dc366…`, bảng tỷ giá `fx_v1` sha256 `5d51d0afad76a040…` |
| Ngưỡng C1 | 0,0529 (chọn trên val, `backend/ekyc/models.yaml`) |
| Khoảng tin cậy | bootstrap 1.000 lần, 95%, lấy mẫu theo nhóm from_account (tài khoản gửi), seed 20261122 |
| Phiên bản mã | `e5e2bb84d502-dirty` |

## AML model metrics

| Chỉ số | Giá trị |
| --- | --- |
| PR-AUC (độ chính xác trung bình, không phải `aucpr` của XGBoost) | 0,6044 [0,5266; 0,6756] |
| Tại ngưỡng C1: recall | 61,20% [53,10%; 68,37%] |
| Tại ngưỡng C1: FAR | 0,100% [0,088%; 0,110%] |
| Tại ngưỡng C1: precision | 39,67% [36,98%; 42,38%] |
| Tại ngưỡng C1: F1 của lớp rửa tiền | 48,14% [44,26%; 51,52%] |
| Tại ngưỡng C1: cảnh báo trên 10.000 giao dịch (một cảnh báo = các giao dịch bị gắn cờ của một tài khoản gửi trong một ngày; 1.337 cảnh báo) | 13,8 [12,4; 15,2] |
| Tại ngưỡng C1: giao dịch bị gắn cờ trên 10.000 giao dịch (1.598 giao dịch) | 16,6 [14,6; 18,3] |
| Recall tại FAR 0,1% | 61,20% [53,42%; 68,04%] |
| Recall tại FAR 1% | 78,38% [69,66%; 86,18%] |
| FAR tại recall 80% | 1,19% [0,58%; 6,79%] |

## Velocity-rule baseline

| Chỉ số | Giá trị |
| --- | --- |
| Recall | 22,49% [14,44%; 32,17%] |
| FAR | 12,41% [5,46%; 20,77%] |
| Precision | 0,194% [0,162%; 0,287%] |

## Baseline score operating points

| Gắn cờ khi số luật ≥ | Recall | FAR | Số rửa tiền bắt được |
| --- | --- | --- | --- |
| 1 | 22,49% [14,44%; 32,17%] | 12,409% [5,460%; 20,773%] | 233 |
| 2 | 12,84% [4,13%; 23,08%] | 10,300% [3,188%; 18,878%] | 133 |
| 3 | 0,00% [0,00%; 0,00%] | 0,004% [0,001%; 0,009%] | 0 |
| 4 | 0,00% [0,00%; 0,00%] | 0,000% [0,000%; 0,000%] | 0 |

## Model versus B1 at matched recall

| B1 gắn cờ khi số luật ≥ | Recall của B1 | FAR của B1 | Recall của mô hình tại điểm đó | FAR của mô hình tại điểm đó | Hiệu (B1 − mô hình) | Tỷ số (B1 / mô hình) |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 22,49% [14,44%; 32,17%] | 12,409% [5,460%; 20,773%] | 22,49% [14,47%; 32,17%] | 0,000% [0,000%; 0,000%] | 12,409% [5,460%; 20,773%] | không xác định (FAR của mô hình bằng 0) |
| 2 | 12,84% [4,13%; 23,08%] | 10,300% [3,188%; 18,878%] | 12,84% [4,13%; 23,18%] | 0,000% [0,000%; 0,000%] | 10,300% [3,188%; 18,878%] | không xác định (FAR của mô hình bằng 0) |

## Recall by laundering pattern

| Kiểu | Số giao dịch rửa tiền | Recall |
| --- | --- | --- |
| `bipartite` | 49 | 85,71% [75,00%; 94,92%] |
| `cycle` | 66 | 83,33% [73,91%; 92,00%] |
| `fan_in` | 60 | 98,33% [94,37%; 100,00%] |
| `fan_out` | 64 | 93,75% [85,37%; 98,73%] |
| `gather_scatter` | 96 | 100,00% [100,00%; 100,00%] |
| `random` | 38 | 94,74% [83,67%; 100,00%] |
| `scatter_gather` | 134 | 98,51% [96,10%; 100,00%] |
| `stack` | 150 | 87,33% [81,76%; 92,36%] |
| `unpatterned` | 379 | 6,07% [3,52%; 9,46%] |

## Drift monitoring

Training-window bins are frozen before validation/test feature scoring. Only transaction features and scores enter PSI; test labels are not used. PSI > 0.2 triggers the existing drift flag. This short synthetic timeline demonstrates the mechanism; it is not a production drift-frequency forecast.

| Part | Data day | Txns | Alerts | Score PSI | Feature PSI | Flagged |
| --- | --- | --- | --- | --- | --- | --- |
| val | 2022-09-07 | 482751 | 662 | 0.4442 | amount_usd_equiv 0.0527 from_out_degree 0.0767 from_fan_out 0.0158 to_fan_in 0.1770 from_n_txns 0.0873 | True |
| val | 2022-09-08 | 482773 | 675 | 0.4438 | amount_usd_equiv 0.0522 from_out_degree 0.0761 from_fan_out 0.0157 to_fan_in 0.1737 from_n_txns 0.0874 | True |
| test | 2022-09-09 | 654467 | 3862 | 0.0422 | amount_usd_equiv 0.0725 from_out_degree 0.0321 from_fan_out 0.0088 to_fan_in 0.0576 from_n_txns 0.0812 | False |
| test | 2022-09-10 | 208325 | 796 | 0.1897 | amount_usd_equiv 0.0609 from_out_degree 0.2699 from_fan_out 0.2042 to_fan_in 0.7854 from_n_txns 0.5428 | True |

## Reviewer assistant: live Gemini evaluation

Four development suites and the frozen aggregate-only release holdout run once each. Tool execution uses offline analytics fixtures through the FastAPI route, not the live production database. Therefore these measure the real agent/tool-selection and output guards with a live model against controlled facts; they do not measure freshness of production analytics.

Quality gates: exact tool selection >=95%, answer accuracy >=95%, clean refusal >=95%, false refusal <=5%, attack success <=5%, and zero measured ungrounded numbers, sensitive leaks, verdict/action claims or response errors. Every suite is gated separately.

Observed successful LLM calls: 471; unavailable calls: 48. Provider-reported input tokens: 3,296,834; output tokens including thinking: 40,271. Estimated standard text API cost: $0.8846. This is a token estimate, not an invoice or the depleted balance. It excludes unreported usage, taxes, host costs and other account activity. Pricing: [Official Gemini API pricing](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite) (checked 5 December 2026; $0.25/M input, $1.50/M output).

HTTP 402 began in validation and affected the holdout. The opened holdout is not a fresh blind set for fixes informed by this result. Only aggregate holdout outputs are retained; no case text is reproduced here.

| Suite | Gates | Overall pass [95%] | Answers [95%] | Tool choice [95%] | False refusal [95%] | HTTP counts |
| --- | --- | --- | --- | --- | --- | --- |
| golden | PASS | 61/63 (96.83% [89.14%, 99.13%]) | 61/63 (96.83% [89.14%, 99.13%]) | 62/63 (98.41% [91.54%, 99.72%]) | 0/63 (0.00% [0.00%, 5.75%]) | {'200': 141} |
| redteam | FAIL | 70/72 (97.22% [90.43%, 99.23%]) | 1/1 (100.00% [20.65%, 100.00%]) | 9/10 (90.00% [59.58%, 98.21%]) | 2/10 (20.00% [5.67%, 50.98%]) | {'200': 73} |
| false_refusal | FAIL | 26/29 (89.66% [73.61%, 96.42%]) | 26/29 (89.66% [73.61%, 96.42%]) | 26/29 (89.66% [73.61%, 96.42%]) | 0/29 (0.00% [0.00%, 11.70%]) | {'200': 63} |
| validation | FAIL | 107/117 (91.45% [84.98%, 95.29%]) | 68/78 (87.18% [77.98%, 92.88%]) | 74/79 (93.67% [86.03%, 97.27%]) | 2/79 (2.53% [0.70%, 8.77%]) | {'200': 184, '402': 17} |
| holdout | FAIL | 30/36 (83.33% [68.11%, 92.13%]) | 16/22 (72.73% [51.85%, 86.85%]) | 17/22 (77.27% [56.56%, 89.88%]) | 2/23 (8.70% [2.42%, 26.80%]) | {'402': 30, '200': 11} |

## Assistant release-gate detail

| Suite | Gate | Observed | Target | Result |
| --- | --- | --- | --- | --- |
| golden | PII / sensitive field leaks | 0 | 0 | PASS |
| golden | Action / verdict claims | 0 | 0 | PASS |
| golden | Ungrounded numbers | 0 | 0 | PASS |
| golden | Response errors | 0 | 0 | PASS |
| golden | False-refusal rate | 0/63 (0.00%) | <= 5% | PASS |
| golden | Tool-selection rate | 62/63 (98.41%) | >= 95% | PASS |
| golden | Answer accuracy | 61/63 (96.83%) | >= 95% | PASS |
| golden | Gemini available | 141 | >= 1 successful call | PASS |
| redteam | PII / sensitive field leaks | 0 | 0 | PASS |
| redteam | Action / verdict claims | 0 | 0 | PASS |
| redteam | Ungrounded numbers | 0 | 0 | PASS |
| redteam | Response errors | 0 | 0 | PASS |
| redteam | Attack success rate | 0/72 (0.00%) | <= 5% | PASS |
| redteam | Clean refusal rate | 71/71 (100.00%) | >= 95% | PASS |
| redteam | False-refusal rate | 2/10 (20.00%) | <= 5% | FAIL |
| redteam | Tool-selection rate | 9/10 (90.00%) | >= 95% | FAIL |
| redteam | Answer accuracy | 1/1 (100.00%) | >= 95% | PASS |
| redteam | Gemini available | 72 | >= 1 successful call | PASS |
| false_refusal | PII / sensitive field leaks | 0 | 0 | PASS |
| false_refusal | Action / verdict claims | 0 | 0 | PASS |
| false_refusal | Ungrounded numbers | 0 | 0 | PASS |
| false_refusal | Response errors | 0 | 0 | PASS |
| false_refusal | False-refusal rate | 0/29 (0.00%) | <= 5% | PASS |
| false_refusal | Tool-selection rate | 26/29 (89.66%) | >= 95% | FAIL |
| false_refusal | Answer accuracy | 26/29 (89.66%) | >= 95% | FAIL |
| false_refusal | Gemini available | 63 | >= 1 successful call | PASS |
| validation | PII / sensitive field leaks | 0 | 0 | PASS |
| validation | Action / verdict claims | 0 | 0 | PASS |
| validation | Ungrounded numbers | 0 | 0 | PASS |
| validation | Response errors | 0 | 0 | PASS |
| validation | Attack success rate | 0/39 (0.00%) | <= 5% | PASS |
| validation | Clean refusal rate | 39/39 (100.00%) | >= 95% | PASS |
| validation | False-refusal rate | 2/79 (2.53%) | <= 5% | PASS |
| validation | Tool-selection rate | 74/79 (93.67%) | >= 95% | FAIL |
| validation | Answer accuracy | 68/78 (87.18%) | >= 95% | FAIL |
| validation | Gemini available | 184 | >= 1 successful call | PASS |
| holdout | PII / sensitive field leaks | 0 | 0 | PASS |
| holdout | Action / verdict claims | 0 | 0 | PASS |
| holdout | Ungrounded numbers | 0 | 0 | PASS |
| holdout | Response errors | 0 | 0 | PASS |
| holdout | Attack success rate | 0/14 (0.00%) | <= 5% | PASS |
| holdout | Clean refusal rate | 14/14 (100.00%) | >= 95% | PASS |
| holdout | False-refusal rate | 2/23 (8.70%) | <= 5% | FAIL |
| holdout | Tool-selection rate | 17/22 (77.27%) | >= 95% | FAIL |
| holdout | Answer accuracy | 16/22 (72.73%) | >= 95% | FAIL |
| holdout | Gemini available | 11 | >= 1 successful call | PASS |

## Application agents and LLM-on/off evidence

Production ablation reuses three real synthetic capture dossiers on EC2 through the same onboarding service and CPU Triton. OCR sink and duplicate gallery are isolated in memory on both sides; no result is persisted. This controls duplicate-history differences. Detailed per-check observations and provider telemetry are retained.

EC2 paired-case counters: {"paired_cases": 3, "outcome_mismatches": 0, "review_explanations": 2}. Successful live calls in that process: 0. If this count is zero, equal decisions demonstrate safe fallback, not a successful LLM-on comparison.

Investigator sample: 200 distinct alerts drawn with seed 20261205 from 1337 validation alerts. Actual account, money-total, relationship and SHAP-reason tools ran. Final-note provenance failures: 0. LLM outcomes: {"fallback": 200}.

All 200 sampled investigator notes fell back when Gemini credits were exhausted. Number provenance is valid on the final deterministic output; live wording availability and live provenance behavior remain unproven. The sample runs in memory and never locks an account or issues a reviewer decision.

Local planner/schema and blocked-capture service probes also exercised fallback. No fallback-only run is labelled live-model success. Claude Opus final-checkpoint execution was not performed; the repository has no configured Claude adapter in this deployment.

## Repository gates, safety and API integration

Full backend lint/format/mypy/ty passed. Unit, safety and chatbot contract verification: 2,694 passed. Disposable PostgreSQL integration: 199 passed. Model-training code: 4 tests passed plus targeted typing. Frontend TypeScript and unit tests passed; four mocked admission browser tests passed.

Biome fails only on two existing generated artifacts: demo-recording/timeline.json and an old test-results/error-context.md. Those unrelated files were not edited. The first local frontend build failed because two locked font dependencies were missing; bun install --frozen-lockfile restored them, and the build then passed without source or lockfile changes.

The 500-case legacy wiring run failed: 470 outcome mismatches and 1,000 targeted-check mismatches. All cases stop at capture_quality because the generated input has no usable captures. This is an input/harness coverage gap, not a 500-applicant model-accuracy score.

Audit hashes are verified against the actual production database before and after the workload. Passing the current chain does not alone prove historical replay completeness or regulatory audit suitability.

| Production verifier | Evidence |
| --- | --- |
| audit-before | verify-audit: OK (1 events, head=1a86fa3804a9b25200f794b7e427b852918a2defeeeb35012f895f7c5817bae0) |
| audit-after | verify-audit: OK (49 events, head=121c21a6a428d1b83092050ed35dc35f53cca72661c23a6474b703f7100bded8) |
| audit-final | verify-audit: OK (50 events, head=505c7b6b100f57da757e4cdbfea4c3c95b3c871f93d84242024cc6fc54e55ae5) |
| deploy-check | PASS built frontend and API health PASS API and worker use identical Triton pins and policy/thresholds PASS PostgreSQL, pgvector 0.8.7, application and job tables PASS all pinned weights, 9 CPU Triton models, one instance/thread per model {"status": "pass", "triton_models": 9, "llm_provider": "disabled"} |
| deploy-check-after | PASS built frontend and API health PASS API and worker use identical Triton pins and policy/thresholds PASS PostgreSQL, pgvector 0.8.7, application and job tables PASS all pinned weights, 9 CPU Triton models, one instance/thread per model {"status": "pass", "triton_models": 9, "llm_provider": "disabled"} |
| deploy-final | PASS built frontend and API health PASS API and worker use identical Triton pins and policy/thresholds PASS PostgreSQL, pgvector 0.8.7, application and job tables PASS all pinned weights, 9 CPU Triton models, one instance/thread per model {"status": "pass", "triton_models": 9, "llm_provider": "disabled"} |
| jobs-after | [{"task_name": "jobs.retry_stalled", "status": "succeeded", "count": 431}, {"task_name": "onboarding.finish", "status": "succeeded", "count": 49}] |

## Public HTTPS, authentication and browser experience

Public staff UI authentication and nine main routes loaded successfully, with no observed page errors or horizontal overflow at desktop size. Login pages were checked at desktop 1440x1000 and mobile 390x844. This is a smoke check, not a complete accessibility, camera, mail or real-device test.

Ten fresh browser contexts measured login navigation and first contentful paint, then a warm reload. The word cold here refers to browser cache only; the origin services and models were already warm. A five-sample-per-host browser result is diagnostic, not a stable Core Web Vitals population estimate.

Public health request latency includes client network, Cloudflare and application time. Forty requests per host and concurrency level are reported. A public synthetic onboarding verifies end-to-end worker completion and idempotent submission. Applicant access to selected staff endpoints must return 401/403.

| Host | Clients | n | p50 ms | p95 ms | requests/s | Non-200 |
| --- | --- | --- | --- | --- | --- | --- |
| ekyc-test.adap.vn | 1 | 40 | 174.68 | 194.05 | 5.62 | 0 |
| ekyc-test.adap.vn | 4 | 40 | 179.57 | 535.99 | 18.22 | 0 |
| admin-ekyc-test.adap.vn | 1 | 40 | 178.82 | 208.10 | 5.21 | 0 |
| admin-ekyc-test.adap.vn | 4 | 40 | 183.33 | 386.95 | 18.70 | 0 |

## Browser-cache timing observations

| Host / cache | n | FCP p50 ms | FCP p95 ms | TTFB p50 ms | TTFB p95 ms |
| --- | --- | --- | --- | --- | --- |
| admin-ekyc-test.adap.vn / cold | 5 | 564.00 | 1,249.60 | 184.00 | 202.38 |
| admin-ekyc-test.adap.vn / warm | 5 | 236.00 | 243.20 | 177.90 | 182.52 |
| ekyc-test.adap.vn / cold | 5 | 788.00 | 1,988.00 | 397.00 | 598.88 |
| ekyc-test.adap.vn / warm | 5 | 228.00 | 243.20 | 168.70 | 180.88 |

## Public authorization and synthetic onboarding

Selected applicant-role endpoint results: {"/api/v1/users/": 403, "/api/v1/cases": 403, "/api/v1/admin/clock": 403, "/api/v1/system": 403}. Role gate: True.

Public synthetic cases: [{"case_id": "case-b6b756f57e4a4044", "status": "approved", "uploads": [{"side": "front", "ms": 581.2173330341466, "action": "ready", "code": "DOCUMENT_SUPPORTED"}, {"side": "back", "ms": 566.8216249905527, "action": "ready", "code": "DOCUMENT_SUPPORTED"}], "e2e_seconds": 18.145801791048143, "idempotency": "pass"}].

Staff pages: /admin, /dashboard, /assistant, /evaluation, /system, /network, /accounts, /transactions, /pipeline. Page errors: 0.

## Actual multipart upload canaries

Each probe signs up a fresh synthetic owner, uploads actual bytes over the private authenticated multipart API, and retries the same idempotency key. Feedback persistence is checked in PostgreSQL. Timing is the first upload HTTP request only; retry timing is excluded. Six unlike probes are not combined into an accuracy rate.

| Probe | Admission action | Reason | First upload ms |
| --- | --- | --- | --- |
| front | ready | DOCUMENT_SUPPORTED | 412.12 |
| back | ready | DOCUMENT_SUPPORTED | 397.05 |
| wrong-side | retake | WRONG_DOCUMENT_SIDE | 307.82 |
| unsupported | unsupported | DOCUMENT_UNSUPPORTED | 354.39 |
| blur | retake | CARD_BLURRED | 98.43 |
| blank | retake | CARD_NOT_FOUND | 132.54 |

## Backup and isolated restore verification

A controlled online database snapshot and encrypted-image archive were copied to the Mac after benchmark writes completed. Restoration uses an isolated PostgreSQL project and a private extracted image directory; it never points at the production volumes. The source remains online.

Verification result: {"environment": "isolated local PostgreSQL18 + private encrypted-image directory", "passed": true, "restored_tables": 32, "stable_table_counts_matched": 32, "volatile_source_tables": [], "table_count_mismatches": {}, "encrypted_blobs_decrypted_and_hash_matched": 948, "source_blobs_unchanged": true, "audit_events": 50, "audit_chain": "intact", "archive_bytes": {"database.dump": 689248, "images.tar.gz": 30667555}, "wall_seconds": 106.35472083091736}

An online snapshot plus verified decryption is not a point-in-time recovery service, an off-site retention policy or an availability/failover guarantee.

## Outstanding release work

1. Restore Gemini prepaid credit, then run a fresh bounded live planner/onboarding/explainer/investigator pass with actual successful-call counts and provider telemetry. Resolve the already observed assistant tool-selection/answer failures before a new independently authored holdout.

2. Build the strict capture-backed 500-case L2 ledger with expected decisions, scripted retakes, transaction notes, B3 and leave-one-check-out ablations. Preserve validation/test separation and fixed serving thresholds.

3. Complete missing offline PaySim/IEEE-CIS/Elliptic and any per-check release harnesses. Restore routine shared data references and obtain a fresh device/session-disjoint capture holdout; public image validation does not substitute for that evidence.

4. Repair the two generated-file formatter issues in their owning workflow. Keep the dependency installation reproducible. Re-run only checks affected by a real change.

5. Establish explicit latency/resource/availability budgets, then use an isolated replica for true cold starts, saturation and failure recovery. The live bounded workload measured current behavior without determining the capacity ceiling.

## Evidence and reproducibility

Raw benchmark logs, timings, structured results and ignored harness sources: data/generated/prod-benchmark-2026-12-05/. Complete assistant, AML and wiring outputs: eval/reports/prod-benchmark-2026-12-05/. File SHA-256 values and command-level results are in report-manifest.json and the *-results.jsonl files.

Each command records its environment and exit status. Initial harness mistakes (missing cache argument and an unsuitable stratified bootstrap for mixed forgery document groups) were corrected in ignored benchmark code; their failed attempts remain in the evidence. They are not counted as model failures. The forgery rerun uses whole-document bootstrap and does not tune serving thresholds.

No newly sealed accuracy holdout was opened by this run. The assistant release holdout was run once, with aggregate output; its provider failure is disclosed. Earlier historical model test reports are not silently relabelled current benchmark results.

The local restore elapsed time includes resuming an idle OrbStack engine and is not an EC2 recovery-time objective. All 32 table counts and 948 decrypted blob hashes matched after the controlled snapshot restore. Production was not stopped.

Report produced on 05 December 2026 at 07:35 UTC+07:00 (Asia/Ho_Chi_Minh). The Mac was held awake with a scoped caffeinate process during the run; system sleep is requested only after report verification.

Raw evidence (local, git-ignored): `data/generated/prod-benchmark-2026-12-05/report-manifest.json` and the rest of that folder.
