# Third-party notices

## full-stack-fastapi-template

This project started from `fastapi/full-stack-fastapi-template`
(https://github.com/fastapi/full-stack-fastapi-template), commit
`aabb90126964a164e02aff39e7c385bb0598236d` (2026-11-03), under the MIT License below. The
template's code is in `backend/app/`, `backend/tests/integration/`, `frontend/`,
`packages/react-email/`, the compose files, `scripts/generate-client.sh`, `scripts/test.sh` and
`deploy/development.md` / `deploy/docker-compose.md`, with changes (project name, database name,
pgvector image, `ekyc` package, test layout, CI, current shadcn/ui components).

Not copied: the template's README, release notes, images, FastAPI Cloud files, copier hook,
release scripts, its own GitHub workflows (except the manual Docker Compose deploy workflow),
its tracked `.env` files and its bundled agent skills.

```
MIT License

Copyright (c) 2019 Sebastián Ramírez

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## shadcn/ui components

`frontend/src/components/ui/` holds components added with the shadcn CLI 4.23.0 from the
shadcn/ui registry (https://ui.shadcn.com, MIT License, Copyright (c) 2023 shadcn).

## MediaPipe Tasks Vision

The onboarding selfie step serves the MediaPipe Tasks Vision WebAssembly runtime
(`@mediapipe/tasks-vision` 1.1.1, https://github.com/google-ai-edge/mediapipe) and the
MediaPipe face landmarker model from our own origin. They are fetched at build time by
`frontend/scripts/fetch-mediapipe.ts` and are not in git. MediaPipe is licensed under the
Apache License 2.0 (https://www.apache.org/licenses/LICENSE-2.0).
