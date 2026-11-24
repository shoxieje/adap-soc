# storage: encrypted image store

**Owner:** Lead.

Card images, liveness frames and stills, encrypted at rest with AES-256-GCM on a local volume
(`data/store/` locally, the `app-image-store` volume in Docker). The key comes from
`IMAGE_STORE_KEY`; the backend refuses the `changethis` placeholder outside development. The
database and every contract hold references (`img-…`), never bytes.

| Module | What |
|---|---|
| `store.py` | `ImageStore.put / get / delete` by reference; `open_store()` from the environment |
| `captures.py` | `load_card(store, capture_id)`, `load_liveness(store, capture_id)`: the record a check starts from |
| `fields.py` | `FieldCipher`: OCR'd card fields encrypted per value for the `cardfield` table, bound to the row, field and column (`ocr` / `corrected`); `keyed_hash()` / `id_number_hash()`: HMAC for the check input hash and for #9 / #10. Every key derived from `IMAGE_STORE_KEY` with its own label |
| `links.py` | `sign_image_token()`, `verify_image_token()`, `LINK_TTL_SECONDS`: 60 s HMAC-SHA256 image-link tokens derived with the `image-link` label |

How a check reads its input:

```python
from ekyc.storage.captures import load_card, load_liveness
from ekyc.storage.store import open_store

store = open_store()
card = load_card(store, check_input.refs["card_front"])  # CardCapture
jpeg = store.get(card.image)  # bytes, the full camera frame
live = load_liveness(store, check_input.refs["liveness_capture"])
frames = [store.get(f.image) for f in live.frames]  # JPEGs at ~decode_fps
```

To make captures without the wizard: `data/make_capture.py` (same ingest as the upload routes).
Outside the app, load the settings with `uv run --env-file ../.env …`.

How staff read images: a reviewer calls `GET /api/v1/cases/{case_id}/images`, which appends one
`case.images_viewed` audit event (`case_id` and image kinds only, never refs) and returns 60 s
signed `/api/v1/images/{token}` URLs minted by `links.py`. Each `<img src>` fetches the
decrypted JPEG directly from `/api/v1/images/{token}` with `Cache-Control: no-store`,
`Referrer-Policy: no-referrer` and `X-Content-Type-Options: nosniff` (no bearer header needed;
the signature is the authorization).

**Contract:** nothing outside this package sees raw image bytes except the checks that need them
and the signed staff image route.
Never reachable from `ekyc.agent` (import boundary). Retention (`app/jobs.py` daily task) and
delete-on-request (`POST /api/v1/users/me/erase`, `app/privacy.py`) erase blobs and PII rows
for non-verified sessions while keeping verified customers on 5-year AML legal hold; the clip
itself is never stored, only its frames.
