"""Triton Async BLS Orchestrator (`ekyc_pipeline`, Python 3.10+ CPU).

Flow:
1. Run `quality` first. If it fails -> immediate early exit (zero downstream calls).
2. Run independent branches in parallel via `asyncio.gather` + `async_exec()`:
   - Document OCR (`ocr_det` -> concurrent `ocr_rec` -> `rules`)
   - Document Forgery (`forgery`, batched [front, back])
   - Deepfake (`deepfake`, batched frames)
   - Face & Liveness (`face_det` -> parallel `face_embed` + `liveness_spoof`)
3. Aggregate all CheckResults (strictly non-PII), separate encrypted-sink OCR fields,
   and still face embedding into a single gRPC response.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

_THIS_DIR = str(Path(__file__).resolve().parent)
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from pipeline_helpers import (  # noqa: E402
    ACTIONS,
    AUDIT_FRAMES,
    DEEPFAKE_FRAMES,
    DEFAULT_THRESHOLDS,
    FORGERY_CLASSES,
    ID_FRAMES,
    MAX_CROWDED_SHARE,
    MIN_FACE_SHARE,
    MIN_PASSIVE_FRAMES,
    PASSIVE_QUANTILE,
    REQUIRED_FIELDS,
    SAME_PERSON,
    SCRFD_OUT_NAMES,
    STRAIGHT,
    Face,
    Quad,
    RuleBasedRegexExtractor,
    TextLine,
    array_to_quad,
    build_safe_ocr_evidence,
    challenge_reasons,
    cosine,
    decode_ctc_greedy,
    decode_image,
    decode_scrfd,
    forgery_attack_score,
    forgery_model_input,
    head_pose,
    l2_normalize,
    label_pose,
    make_check_result,
    mask_id,
    max_step,
    performed_actions,
    pick_frames,
    postprocess_ocr_det,
    preprocess_arcface,
    preprocess_deepfake,
    preprocess_live1,
    preprocess_ocr_det,
    preprocess_ocr_rec,
    preprocess_scrfd,
    softmax_if_needed,
    status_from_score,
    straighten_card_ocr,
    straighten_forgery,
    suppress_red_overlay,
)

try:
    import triton_python_backend_utils as pb_utils
except ImportError:
    pb_utils = None


def _extract_bytes_list(tensor: Any) -> list[bytes]:
    if tensor is None:
        return []
    out: list[bytes] = []
    for val in tensor.as_numpy().reshape(-1):
        if isinstance(val, (bytes, bytearray)):
            raw = bytes(val)
        elif isinstance(val, np.bytes_):
            raw = bytes(val)
        elif isinstance(val, str):
            raw = val.encode("utf-8")
        else:
            raw = bytes(val)
        if raw:
            out.append(raw)
    return out


def _extract_optional_bytes(tensor: Any) -> bytes | None:
    items = _extract_bytes_list(tensor)
    return items[0] if items else None


def _extract_optional_str(tensor: Any) -> str:
    raw = _extract_optional_bytes(tensor)
    return raw.decode("utf-8") if raw is not None else ""


def _decode_bytes_scalar(arr: np.ndarray) -> str:
    val = arr.reshape(-1)[0]
    if isinstance(val, (bytes, bytearray, np.bytes_)):
        return bytes(val).decode("utf-8")
    return str(val)


def _merge_thresholds(raw_json: str) -> dict[str, dict[str, Any]]:
    merged = {k: dict(v) for k, v in DEFAULT_THRESHOLDS.items()}
    if not raw_json:
        return merged
    parsed = json.loads(raw_json)
    if isinstance(parsed, dict):
        for k, v in parsed.items():
            if isinstance(v, dict):
                merged[k] = dict(v)
    return merged


class TritonPythonModel:
    """Triton BLS orchestrator for `ekyc_pipeline`."""

    def initialize(self, args: dict[str, Any]) -> None:  # noqa: ARG002
        return None

    async def _call_model(
        self,
        model_name: str,
        inputs: list[Any],
        output_names: list[str],
        invoked: set[str],
    ) -> dict[str, np.ndarray]:
        invoked.add(model_name)
        req = pb_utils.InferenceRequest(
            model_name=model_name,
            requested_output_names=output_names,
            inputs=inputs,
        )
        resp = await req.async_exec()
        if resp.has_error():
            raise RuntimeError(f"{model_name} BLS error: {resp.error().message()}")
        return {
            name: np.asarray(pb_utils.get_output_tensor_by_name(resp, name).as_numpy())
            for name in output_names
        }

    async def _run_quality(
        self,
        front_bytes: bytes,
        back_bytes: bytes | None,
        cfg: dict[str, Any],
        invoked: set[str],
    ) -> tuple[dict[str, Any], bool, Quad | None, Quad | None]:
        t0 = time.perf_counter()
        threshold = cfg.get("threshold")
        q_inputs = [
            pb_utils.Tensor("image_front", np.array([front_bytes], dtype=np.object_)),
        ]
        if back_bytes:
            q_inputs.append(
                pb_utils.Tensor("image_back", np.array([back_bytes], dtype=np.object_))
            )
        thr_val = float(threshold) if threshold is not None else 0.5
        q_inputs.append(pb_utils.Tensor("threshold", np.array([thr_val], dtype=np.float32)))

        out = await self._call_model(
            "quality",
            q_inputs,
            ["score", "passed", "quad_front", "quad_back", "reasons_json", "evidence_json"],
            invoked,
        )
        score = float(out["score"].reshape(-1)[0])
        passed = bool(out["passed"].reshape(-1)[0])
        q_front = array_to_quad(out["quad_front"])
        q_back = array_to_quad(out["quad_back"])
        reasons = json.loads(_decode_bytes_scalar(out["reasons_json"]))
        evidence = json.loads(_decode_bytes_scalar(out["evidence_json"]))
        latency_ms = round((time.perf_counter() - t0) * 1000)

        if score < 0.0:
            res = make_check_result(
                "quality_gate",
                cfg,
                status="error",
                score=None,
                reasons=reasons,
                evidence={},
                model_version="opencv-v2",
                latency_ms=latency_ms,
            )
            return res, False, None, None

        if threshold is None:
            res = make_check_result(
                "quality_gate",
                cfg,
                status="error",
                score=score,
                reasons=["THRESHOLD_NOT_SET"],
                evidence=evidence,
                model_version="opencv-v2",
                latency_ms=latency_ms,
            )
            return res, False, q_front, q_back

        status = status_from_score(score, cfg)
        res = make_check_result(
            "quality_gate",
            cfg,
            status=status,
            score=score,
            reasons=reasons,
            evidence=evidence,
            model_version="opencv-v2",
            latency_ms=latency_ms,
        )
        return res, passed, q_front, q_back

    async def _run_ocr_and_rules(
        self,
        sides: list[tuple[str, Image.Image, Quad | None]],
        as_of_iso: str,
        ocr_cfg: dict[str, Any],
        rules_cfg: dict[str, Any],
        invoked: set[str],
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        t0 = time.perf_counter()
        fields: dict[str, str] = {}
        confidences: dict[str, float] = {}
        sides_scanned: list[str] = []
        total_lines = 0
        rec_sem = asyncio.Semaphore(4)

        async def _rec_crop(crop_rgb: np.ndarray, box: tuple[int, int, int, int]) -> TextLine | None:
            async with rec_sem:
                blob = preprocess_ocr_rec(crop_rgb).astype(np.float32)
                out = await self._call_model(
                    "ocr_rec",
                    [pb_utils.Tensor("image", blob)],
                    ["logits"],
                    invoked,
                )
            text, conf = decode_ctc_greedy(out["logits"])
            if not text:
                return None
            return TextLine(
                text=text,
                confidence=conf,
                box=(float(box[0]), float(box[1]), float(box[2]), float(box[3])),
            )

        for side_name, img, quad in sides:
            card_img = straighten_card_ocr(img, quad)
            rgb = suppress_red_overlay(np.asarray(card_img, dtype=np.uint8))
            orig_h, orig_w = rgb.shape[:2]

            det_blob, sx, sy = preprocess_ocr_det(rgb)
            det_out = await self._call_model(
                "ocr_det",
                [pb_utils.Tensor("x", det_blob.astype(np.float32))],
                ["fetch_name_0"],
                invoked,
            )
            boxes = postprocess_ocr_det(det_out["fetch_name_0"], sx, sy, orig_w, orig_h)
            rec_tasks = [
                _rec_crop(rgb[y1:y2, x1:x2], (x1, y1, x2, y2))
                for (x1, y1, x2, y2) in boxes
                if rgb[y1:y2, x1:x2].size > 0
            ]
            rec_results = await asyncio.gather(*rec_tasks) if rec_tasks else []
            lines = [ln for ln in rec_results if ln is not None]

            sides_scanned.append(side_name)
            total_lines += len(lines)
            side_fields, side_confs = RuleBasedRegexExtractor.parse_lines(lines)
            for k, v in side_fields.items():
                if k not in fields:
                    fields[k] = v
                    confidences[k] = side_confs.get(k, 0.0)

        ocr_ms = round((time.perf_counter() - t0) * 1000)

        if not fields:
            ocr_res = make_check_result(
                "ocr",
                ocr_cfg,
                status="error",
                score=None,
                reasons=["UNREADABLE_FIELD"],
                evidence={},
                model_version="ocr-1/ppocrv3-viesvtr-v7",
                latency_ms=ocr_ms,
            )
        else:
            detected_keys = [k for k, v in fields.items() if v]
            missing_required = [k for k in REQUIRED_FIELDS if not fields.get(k)]
            masked_id = mask_id(fields.get("id_number", ""))
            detected_set = set(detected_keys)
            field_confs = [
                confidences.get(k, 0.0) if k in detected_set else 0.0
                for k in REQUIRED_FIELDS
            ]
            mean_conf = float(np.clip(float(np.mean(field_confs)) if field_confs else 0.0, 0.0, 1.0))
            evidence = build_safe_ocr_evidence(
                detected_keys=detected_keys,
                missing_required=missing_required,
                confidences=confidences,
                id_masked=masked_id,
                mean_conf=mean_conf,
                sides_scanned=sides_scanned,
                total_lines=total_lines,
            )
            if ocr_cfg.get("threshold") is None:
                ocr_res = make_check_result(
                    "ocr",
                    ocr_cfg,
                    status="error",
                    score=mean_conf,
                    reasons=["THRESHOLD_NOT_SET"],
                    evidence=evidence,
                    model_version="ocr-1/ppocrv3-viesvtr-v7",
                    latency_ms=ocr_ms,
                )
            else:
                status = status_from_score(mean_conf, ocr_cfg)
                reasons: list[str] = []
                if evidence.get("missing_fields"):
                    reasons.append("MISSING_REQUIRED_FIELDS")
                if status != "pass":
                    reasons.append("OCR_UNCERTAIN")
                ocr_res = make_check_result(
                    "ocr",
                    ocr_cfg,
                    status=status,
                    score=mean_conf,
                    reasons=sorted(set(reasons)),
                    evidence=evidence,
                    model_version="ocr-1/ppocrv3-viesvtr-v7",
                    latency_ms=ocr_ms,
                )

        # Chain Check #3 CCCDRules inside Triton
        t_rules = time.perf_counter()
        rules_out = await self._call_model(
            "rules",
            [
                pb_utils.Tensor("fields_json", np.array([json.dumps(fields).encode("utf-8")], dtype=np.object_)),
                pb_utils.Tensor("as_of", np.array([as_of_iso.encode("utf-8")], dtype=np.object_)),
            ],
            ["status", "score", "reasons_json", "evidence_json"],
            invoked,
        )
        rules_ms = round((time.perf_counter() - t_rules) * 1000)
        r_status = _decode_bytes_scalar(rules_out["status"])
        r_score_raw = float(rules_out["score"].reshape(-1)[0])
        r_score = None if r_score_raw < 0.0 else r_score_raw
        r_reasons = json.loads(_decode_bytes_scalar(rules_out["reasons_json"]))
        r_evidence = json.loads(_decode_bytes_scalar(rules_out["evidence_json"]))
        rules_res = make_check_result(
            "cccd_rules",
            rules_cfg,
            status=r_status,
            score=r_score,
            reasons=r_reasons,
            evidence=r_evidence,
            model_version="cccd-rules-v1",
            latency_ms=rules_ms,
        )

        ocr_fields_payload = {"fields": fields, "confidences": confidences}
        return ocr_res, rules_res, ocr_fields_payload

    async def _run_forgery(
        self,
        sides: list[tuple[str, Image.Image, Quad | None]],
        cfg: dict[str, Any],
        invoked: set[str],
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        batch_tensors = [
            forgery_model_input(straighten_forgery(img, quad))
            for _, img, quad in sides
        ]
        blob = np.ascontiguousarray(np.stack(batch_tensors, axis=0).astype(np.float32))
        out = await self._call_model(
            "forgery",
            [pb_utils.Tensor("card", blob)],
            ["probs"],
            invoked,
        )
        raw_batch = np.asarray(out["probs"], dtype=np.float32)

        scores: list[float] = []
        predicted_attacks: list[str] = []
        evidence: dict[str, Any] = {"classes": list(FORGERY_CLASSES)}
        for idx, (side_name, _, _) in enumerate(sides):
            probs = softmax_if_needed(raw_batch[idx])
            side_risk = forgery_attack_score(probs)
            scores.append(side_risk)
            pred_cls = FORGERY_CLASSES[int(np.argmax(probs))]
            if pred_cls == "recapture":
                predicted_attacks.append("RECAPTURE_SUSPECTED")
            elif pred_cls == "edit":
                predicted_attacks.append("EDIT_SUSPECTED")
            evidence[f"{side_name}_risk"] = round(side_risk, 4)
            evidence[f"{side_name}_probs"] = {
                cls: round(float(p), 4) for cls, p in zip(FORGERY_CLASSES, probs)
            }

        final_risk = float(np.clip(max(scores) if scores else 0.0, 0.0, 1.0))
        latency_ms = round((time.perf_counter() - t0) * 1000)

        if cfg.get("threshold") is None:
            return make_check_result(
                "forgery",
                cfg,
                status="error",
                score=final_risk,
                reasons=["THRESHOLD_NOT_SET"],
                evidence=evidence,
                model_version="FRG-1/r03",
                latency_ms=latency_ms,
            )

        status = status_from_score(final_risk, cfg)
        reasons: list[str] = []
        if status in ("fail", "hard_fail"):
            reasons.append("FORGED_DOCUMENT")
            reasons.extend(predicted_attacks)
        return make_check_result(
            "forgery",
            cfg,
            status=status,
            score=final_risk,
            reasons=sorted(set(reasons)),
            evidence=evidence,
            model_version="FRG-1/r03",
            latency_ms=latency_ms,
        )

    async def _run_deepfake(
        self,
        still_img: Image.Image,
        frames: list[Image.Image],
        cfg: dict[str, Any],
        invoked: set[str],
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        picked = [frames[i] for i in pick_frames(len(frames), DEEPFAKE_FRAMES)] if frames else []
        all_imgs = [still_img, *picked]
        blobs = [preprocess_deepfake(im) for im in all_imgs]

        logits_all: list[float] = []
        for start in range(0, len(blobs), 4):
            chunk = np.ascontiguousarray(np.stack(blobs[start : start + 4], axis=0).astype(np.float32))
            out = await self._call_model(
                "deepfake",
                [pb_utils.Tensor("pixel_values", chunk)],
                ["logits"],
                invoked,
            )
            for v in np.asarray(out["logits"]).reshape(-1):
                logits_all.append(float(v))

        probs = [float(1.0 / (1.0 + np.exp(-logit))) for logit in logits_all]
        score = float(np.clip(float(np.median(probs)), 0.0, 1.0))
        latency_ms = round((time.perf_counter() - t0) * 1000)
        evidence = {
            "liveness_capture": "triton_inline",
            "images_scored": len(probs),
            "p_fake_max": round(max(probs), 4),
        }
        if cfg.get("threshold") is None:
            return make_check_result(
                "deepfake",
                cfg,
                status="error",
                score=score,
                reasons=["THRESHOLD_NOT_SET"],
                evidence=evidence,
                model_version="communityforensics/vit-s-384",
                latency_ms=latency_ms,
            )
        status = status_from_score(score, cfg)
        return make_check_result(
            "deepfake",
            cfg,
            status=status,
            score=score,
            reasons=[],
            evidence=evidence,
            model_version="communityforensics/vit-s-384",
            latency_ms=latency_ms,
        )

    async def _detect_face(
        self, img: Image.Image, input_size: int, sem: asyncio.Semaphore, invoked: set[str]
    ) -> list[Face]:
        blob, scale = preprocess_scrfd(img, input_size)
        async with sem:
            out = await self._call_model(
                "face_det",
                [pb_utils.Tensor("input.1", blob.astype(np.float32))],
                list(SCRFD_OUT_NAMES),
                invoked,
            )
        return decode_scrfd([out[name] for name in SCRFD_OUT_NAMES], input_size, scale)

    async def _embed_batch(
        self, crops: list[np.ndarray], invoked: set[str]
    ) -> list[np.ndarray]:
        if not crops:
            return []
        vecs: list[np.ndarray] = []
        for start in range(0, len(crops), 8):
            chunk = np.ascontiguousarray(np.stack(crops[start : start + 8], axis=0).astype(np.float32))
            out = await self._call_model(
                "face_embed",
                [pb_utils.Tensor("input.1", chunk)],
                ["683"],
                invoked,
            )
            arr = np.asarray(out["683"], dtype=np.float64)
            for row in arr:
                vecs.append(l2_normalize(row))
        return vecs

    async def _spoof_batch(
        self, crops: list[np.ndarray], invoked: set[str]
    ) -> list[float]:
        if not crops:
            return []
        scores: list[float] = []
        for start in range(0, len(crops), 8):
            chunk = np.ascontiguousarray(np.stack(crops[start : start + 8], axis=0).astype(np.float32))
            out = await self._call_model(
                "liveness_spoof",
                [pb_utils.Tensor("input", chunk)],
                ["probs"],
                invoked,
            )
            arr = np.asarray(out["probs"], dtype=np.float64)
            for row in arr:
                scores.append(float(row[1]))
        return scores

    async def _run_face_and_liveness(
        self,
        card_img: Image.Image,
        still_img: Image.Image,
        frames: list[Image.Image],
        t_ms_list: list[int],
        challenge: list[str],
        fm_cfg: dict[str, Any],
        live_cfg: dict[str, Any],
        invoked: set[str],
    ) -> tuple[dict[str, Any], dict[str, Any] | None, np.ndarray, bool]:
        t_start = time.perf_counter()
        det_sem = asyncio.Semaphore(4)

        # FaceMatch detects at 640 on card_front and still; Liveness detects at 320 on still + frames.
        det_tasks = [
            self._detect_face(card_img, 640, det_sem, invoked),
            self._detect_face(still_img, 640, det_sem, invoked),
        ]
        if frames:
            det_tasks.append(self._detect_face(still_img, 320, det_sem, invoked))
            for fr in frames:
                det_tasks.append(self._detect_face(fr, 320, det_sem, invoked))

        det_results = await asyncio.gather(*det_tasks)
        card_faces = det_results[0]
        still_faces_640 = det_results[1]

        # Prepare FaceMatch embedding inputs
        fm_error: str | None = None
        if not card_faces:
            fm_error = "NO_FACE_ON_CARD"
        elif len(card_faces) > 1:
            fm_error = "MULTIPLE_FACES_ON_CARD"
        elif not still_faces_640:
            fm_error = "NO_FACE"

        fm_crops: list[np.ndarray] = []
        if fm_error is None:
            fm_crops = [
                preprocess_arcface(card_img, card_faces[0]),
                preprocess_arcface(still_img, still_faces_640[0]),
            ]
        elif still_faces_640 and not frames:
            # Still extract still_embedding for DuplicateFace even if card had no face
            fm_crops = [preprocess_arcface(still_img, still_faces_640[0])]

        # Prepare Liveness active analysis + embedding/spoof crops
        live_error: str | None = None
        live_crops_id: list[np.ndarray] = []
        live_crops_spoof: list[np.ndarray] = []
        live_meta: dict[str, Any] = {}

        if frames:
            if any(a not in (*ACTIONS, STRAIGHT) for a in challenge):
                live_error = "UNKNOWN_CHALLENGE"
            else:
                still_faces_320 = det_results[2]
                if not still_faces_320:
                    live_error = "NO_FACE"
                else:
                    ref_face = still_faces_320[0]
                    straight = head_pose(ref_face)
                    faces_by_idx: dict[int, Face] = {}
                    crowded = 0
                    for idx, found in enumerate(det_results[3:]):
                        if found:
                            faces_by_idx[idx] = found[0]
                        if len(found) > 1:
                            crowded += 1

                    seen = sorted(faces_by_idx)
                    face_share = len(seen) / len(frames)
                    poses = [head_pose(faces_by_idx[i]) for i in seen]
                    labels = [label_pose(p, straight) for p in poses]
                    performed = performed_actions(labels, poses, straight)
                    step = max_step(poses, [t_ms_list[i] for i in seen])

                    reasons: list[str] = []
                    if face_share < MIN_FACE_SHARE:
                        reasons.append("FACE_LOST")
                    if crowded / len(frames) > MAX_CROWDED_SHARE:
                        reasons.append("MULTIPLE_FACES")
                    reasons += challenge_reasons(challenge, performed, step)

                    peaks = [seen[p.peak] for p in performed]
                    if seen:
                        rest = [seen[k] for k in pick_frames(len(seen), ID_FRAMES)]
                        chosen_id = list(dict.fromkeys([*peaks, *rest]))[:ID_FRAMES]
                        live_crops_id = [
                            preprocess_arcface(still_img, ref_face),
                            *(preprocess_arcface(frames[i], faces_by_idx[i]) for i in chosen_id),
                        ]
                    frontal = [seen[k] for k, lab in enumerate(labels) if lab == STRAIGHT]
                    passive_idx = frontal if len(frontal) >= MIN_PASSIVE_FRAMES else seen
                    live_crops_spoof = [
                        *(preprocess_live1(frames[i], faces_by_idx[i]) for i in passive_idx),
                        preprocess_live1(still_img, ref_face),
                    ]
                    live_meta = {
                        "frames_analysed": len(frames),
                        "face_share": face_share,
                        "performed": [p.action for p in performed],
                        "step": step,
                        "reasons": reasons,
                        "peaks": peaks,
                        "passive_idx": passive_idx,
                    }

        # Run face_embed and liveness_spoof concurrently
        all_embed_crops = [*fm_crops, *live_crops_id]
        embed_vecs, spoof_vals = await asyncio.gather(
            self._embed_batch(all_embed_crops, invoked),
            self._spoof_batch(live_crops_spoof, invoked),
        )

        total_ms = round((time.perf_counter() - t_start) * 1000)

        # Assemble FaceMatch result
        still_embedding = np.zeros(512, dtype=np.float32)
        has_still_embedding = False
        if fm_error is not None:
            if fm_crops:
                still_embedding = embed_vecs[0].astype(np.float32)
                has_still_embedding = True
            fm_res = make_check_result(
                "face_match",
                fm_cfg,
                status="error",
                score=None,
                reasons=[fm_error],
                evidence={},
                model_version="insightface/buffalo_l",
                latency_ms=total_ms,
            )
        else:
            sim = cosine(embed_vecs[0], embed_vecs[1])
            still_embedding = embed_vecs[1].astype(np.float32)
            has_still_embedding = True
            fm_score = max(0.0, sim)
            fm_ev = {
                "card_capture": "triton_inline",
                "liveness_capture": "triton_inline",
                "cosine": round(sim, 4),
                "card_face_px": round(card_faces[0].box[2] - card_faces[0].box[0]),
            }
            if fm_cfg.get("threshold") is None:
                fm_res = make_check_result(
                    "face_match",
                    fm_cfg,
                    status="error",
                    score=fm_score,
                    reasons=["THRESHOLD_NOT_SET"],
                    evidence=fm_ev,
                    model_version="insightface/buffalo_l",
                    latency_ms=total_ms,
                )
            else:
                fm_res = make_check_result(
                    "face_match",
                    fm_cfg,
                    status=status_from_score(fm_score, fm_cfg),
                    score=fm_score,
                    reasons=[],
                    evidence=fm_ev,
                    model_version="insightface/buffalo_l",
                    latency_ms=total_ms,
                )

        # Assemble Liveness result
        live_res: dict[str, Any] | None = None
        if frames:
            if live_error is not None:
                live_res = make_check_result(
                    "liveness",
                    live_cfg,
                    status="error",
                    score=None,
                    reasons=[live_error],
                    evidence={},
                    model_version="LIVE-1/r02+insightface/buffalo_l",
                    latency_ms=total_ms,
                )
            else:
                live_embed_vecs = embed_vecs[len(fm_crops) :]
                if live_embed_vecs:
                    ref_vec = live_embed_vecs[0]
                    still_embedding = ref_vec.astype(np.float32)
                    has_still_embedding = True
                    id_min = (
                        min(cosine(ref_vec, v) for v in live_embed_vecs[1:])
                        if len(live_embed_vecs) > 1
                        else None
                    )
                else:
                    id_min = None

                reasons = list(live_meta["reasons"])
                if id_min is not None and id_min < SAME_PERSON:
                    reasons.append("IDENTITY_CHANGED")

                score = float(np.quantile(spoof_vals, PASSIVE_QUANTILE))
                passive_idx = live_meta["passive_idx"]
                p_live = {
                    idx_f: spoof_vals[k] for k, idx_f in enumerate(passive_idx)
                }
                least_live = [min(p_live, key=lambda i: p_live[i])] if p_live else []
                audit = list(dict.fromkeys([*live_meta["peaks"], *least_live]))
                live_ev = {
                    "liveness_capture": "triton_inline",
                    "frames_analysed": live_meta["frames_analysed"],
                    "face_share": round(live_meta["face_share"], 3),
                    "challenge": [a for a in challenge if a != STRAIGHT],
                    "performed": live_meta["performed"],
                    "max_pose_step": round(live_meta["step"], 3),
                    "identity_min_cosine": None if id_min is None else round(id_min, 4),
                    "passive_frames": len(spoof_vals),
                    "passive_quantile": round(score, 4),
                    "passive_min": round(min(spoof_vals), 4),
                    "audit_frames": [f"frame_{i}" for i in audit[:AUDIT_FRAMES]],
                }
                if reasons:
                    l_status, l_reasons = "fail", reasons
                elif live_cfg.get("threshold") is None:
                    l_status, l_reasons = "error", ["THRESHOLD_NOT_SET"]
                else:
                    l_status = status_from_score(score, live_cfg)
                    l_reasons = ["PASSIVE_SPOOF"] if l_status in ("fail", "hard_fail") else []
                live_res = make_check_result(
                    "liveness",
                    live_cfg,
                    status=l_status,
                    score=score,
                    reasons=l_reasons,
                    evidence=live_ev,
                    model_version="LIVE-1/r02+insightface/buffalo_l",
                    latency_ms=total_ms,
                )

        return fm_res, live_res, still_embedding, has_still_embedding

    async def _process_one(self, request: Any) -> Any:
        front_bytes = _extract_optional_bytes(
            pb_utils.get_input_tensor_by_name(request, "card_front")
        )
        back_bytes = _extract_optional_bytes(
            pb_utils.get_input_tensor_by_name(request, "card_back")
        )
        still_bytes = _extract_optional_bytes(
            pb_utils.get_input_tensor_by_name(request, "still_image")
        )
        frame_bytes_list = _extract_bytes_list(
            pb_utils.get_input_tensor_by_name(request, "liveness_frames")
        )
        t_ms_tensor = pb_utils.get_input_tensor_by_name(request, "liveness_t_ms")
        t_ms_list = (
            [int(x) for x in t_ms_tensor.as_numpy().reshape(-1)]
            if t_ms_tensor is not None and t_ms_tensor.as_numpy().size > 0
            else [i * 100 for i in range(len(frame_bytes_list))]
        )
        challenge_str = _extract_optional_str(
            pb_utils.get_input_tensor_by_name(request, "challenge_json")
        )
        challenge: list[str] = (
            json.loads(challenge_str) if challenge_str else [STRAIGHT]
        )
        as_of_iso = _extract_optional_str(
            pb_utils.get_input_tensor_by_name(request, "as_of")
        ) or date.today().isoformat()
        thresholds = _merge_thresholds(
            _extract_optional_str(pb_utils.get_input_tensor_by_name(request, "thresholds_json"))
        )

        invoked: set[str] = set()
        empty_emb = np.zeros(512, dtype=np.float32)

        if not front_bytes:
            err_q = make_check_result(
                "quality_gate",
                thresholds["quality_gate"],
                status="error",
                score=None,
                reasons=["MISSING_INPUT"],
                evidence={},
                model_version="opencv-v2",
                latency_ms=0,
            )
            return self._build_response(
                early_exit=True,
                invoked=invoked,
                results={"quality_gate": err_q},
                ocr_fields={"fields": {}, "confidences": {}},
                still_embedding=empty_emb,
                has_still_embedding=False,
            )

        # Step 1: Quality Gate (Sequential)
        q_res, q_passed, q_front, q_back = await self._run_quality(
            front_bytes, back_bytes, thresholds["quality_gate"], invoked
        )
        if not q_passed:
            return self._build_response(
                early_exit=True,
                invoked=invoked,
                results={"quality_gate": q_res},
                ocr_fields={"fields": {}, "confidences": {}},
                still_embedding=empty_emb,
                has_still_embedding=False,
            )

        # Decode images once for parallel downstream branches
        front_img = decode_image(front_bytes)
        sides: list[tuple[str, Image.Image, Quad | None]] = [("front", front_img, q_front)]
        if back_bytes:
            sides.append(("back", decode_image(back_bytes), q_back))

        still_img = decode_image(still_bytes) if still_bytes else None
        frames = [decode_image(fb) for fb in frame_bytes_list] if frame_bytes_list else []
        if len(t_ms_list) < len(frames):
            t_ms_list = [i * 100 for i in range(len(frames))]

        # Step 2: Run independent branches concurrently via async_exec()
        ocr_task = self._run_ocr_and_rules(
            sides, as_of_iso, thresholds["ocr"], thresholds["cccd_rules"], invoked
        )
        forgery_task = self._run_forgery(sides, thresholds["forgery"], invoked)

        tasks: list[Any] = [ocr_task, forgery_task]
        if still_img is not None:
            tasks.append(
                self._run_deepfake(still_img, frames, thresholds["deepfake"], invoked)
            )
            tasks.append(
                self._run_face_and_liveness(
                    front_img,
                    still_img,
                    frames,
                    t_ms_list,
                    challenge,
                    thresholds["face_match"],
                    thresholds["liveness"],
                    invoked,
                )
            )

        gathered = await asyncio.gather(*tasks)
        ocr_res, rules_res, ocr_fields_payload = gathered[0]
        forgery_res = gathered[1]

        results: dict[str, Any] = {
            "quality_gate": q_res,
            "ocr": ocr_res,
            "cccd_rules": rules_res,
            "forgery": forgery_res,
        }
        still_embedding = empty_emb
        has_still_embedding = False

        if still_img is not None:
            results["deepfake"] = gathered[2]
            fm_res, live_res, still_embedding, has_still_embedding = gathered[3]
            results["face_match"] = fm_res
            if live_res is not None:
                results["liveness"] = live_res

        return self._build_response(
            early_exit=False,
            invoked=invoked,
            results=results,
            ocr_fields=ocr_fields_payload,
            still_embedding=still_embedding,
            has_still_embedding=has_still_embedding,
        )

    def _build_response(
        self,
        *,
        early_exit: bool,
        invoked: set[str],
        results: dict[str, Any],
        ocr_fields: dict[str, Any],
        still_embedding: np.ndarray,
        has_still_embedding: bool,
    ) -> Any:
        out_tensors = [
            pb_utils.Tensor("early_exit", np.array([early_exit], dtype=np.bool_)),
            pb_utils.Tensor(
                "models_invoked_json",
                np.array([json.dumps(sorted(invoked)).encode("utf-8")], dtype=np.object_),
            ),
            pb_utils.Tensor(
                "results_json",
                np.array([json.dumps(results).encode("utf-8")], dtype=np.object_),
            ),
            pb_utils.Tensor(
                "ocr_fields_json",
                np.array([json.dumps(ocr_fields).encode("utf-8")], dtype=np.object_),
            ),
            pb_utils.Tensor(
                "still_embedding",
                np.asarray(still_embedding, dtype=np.float32).reshape(512),
            ),
            pb_utils.Tensor(
                "has_still_embedding",
                np.array([has_still_embedding], dtype=np.bool_),
            ),
        ]
        return pb_utils.InferenceResponse(output_tensors=out_tensors)

    async def execute(self, requests: list[Any]) -> list[Any]:
        if pb_utils is None:
            raise RuntimeError("triton_python_backend_utils is not available")
        return list(await asyncio.gather(*(self._process_one(req) for req in requests)))

    def finalize(self) -> None:
        return None
