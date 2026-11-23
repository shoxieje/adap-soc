# Agentic eKYC - Frontend

**Owner:** Lead. Applicant wizard (consent, CCCD upload, selfie, result), reviewer console (HITL
queue, scores, thresholds, confidence warnings, rule trace), admin and evidence pages.
`src/client/` is generated from the backend's OpenAPI schema (`bash scripts/generate-client.sh`);
never edit it by hand.

The rest of this file is the upstream template's guide.

The frontend is built with [Vite](https://vitejs.dev/), [React](https://react.dev/), [TypeScript](https://www.typescriptlang.org/), [TanStack Query](https://tanstack.com/query), [TanStack Router](https://tanstack.com/router), [Tailwind CSS](https://tailwindcss.com/), and [shadcn/ui](https://ui.shadcn.com/).

## Requirements

- [Bun](https://bun.sh/)

## Quick Start

From the project root, install the dependencies and start the frontend development server:

```bash
bun install
bun run dev
```

Then open <http://localhost:5173/> in your browser.

Run `uv run bash scripts/prestart.sh` and `uv run fastapi dev` from the `backend` directory, with PostgreSQL running in Docker Compose. See [../deploy/development.md](../deploy/development.md) for the complete setup.

To serve the frontend with FastAPI, run `bun run build` from the `frontend` directory and open `http://localhost:8000`.

Check `frontend/package.json` to see the other available commands.

## Removing the Frontend

If you are developing an API-only app and want to remove the frontend, you can do it easily:

- Remove the `./frontend` directory.

- In the `backend/app/main.py` file, remove the `app.frontend()` call.

- In the `backend/Dockerfile` file, remove the frontend build stage and the `COPY --from=frontend-build` instruction.

- In the `compose.override.yml` file, remove the `playwright` service.

- In the `.github/workflows/deploy.yml` file, remove the **Set up Bun**, **Install frontend dependencies**, and **Build frontend** steps.

- In the `.fastapicloudignore` file, remove the `!backend/app/frontend/` entry.

Done, you now have an API-only app. 🤓

## Generate Client

### Automatically

- From the project root, run the script:

```bash
bash ./scripts/generate-client.sh
```

- Commit the changes.

### Manually

- Make sure the backend is running.

- Download the OpenAPI JSON file from `http://localhost:8000/api/v1/openapi.json` and copy it to a new file `openapi.json` at the root of the `frontend` directory.

- To generate the frontend client, run:

```bash
bun run generate-client
```

- Commit the changes.

Regenerate the client whenever backend changes affect the OpenAPI schema.

## Using a Remote API

By default, the built frontend uses the same origin as the FastAPI app. If you want to use a remote API while running the Vite development server, you can set the environment variable `VITE_API_URL` to the URL of the remote API. For example, you can set it in the `frontend/.env` file:

```env
VITE_API_URL=https://my-domain.example.com
```

Then, when you run the frontend, it will use that URL as the base URL for the API.

## Live Camera Capture

The onboarding wizard uses the live camera (D-033). Browsers allow the camera only on `https` or `http://localhost`, so a phone opening the dev server at `http://<laptop-ip>:5173` gets no camera. Test on a laptop at `localhost`, or on the deployed HTTPS URL.

The selfie step uses the MediaPipe face landmarker. `bun run dev` and `bun run build` first run `scripts/fetch-mediapipe.ts`, which copies the WASM runtime from `node_modules` and downloads the model (3.8 MB, checked against a pinned SHA-256) into `public/mediapipe/` (git-ignored). The first run needs network access.

In `bun run dev` only, the capture screen shows the live hint metrics (brightness, glare, sharpness, motion) for tuning the thresholds in `src/components/Onboarding/camera/frameQuality.ts` and `faceHints.ts`.

## Mock Mode (demo without a backend)

```bash
bun run dev:mock
```

Every API call is answered in the browser by `src/mock` (an axios adapter installed when `VITE_MOCK_API=1`, set in `.env.mock`). The pages call the same functions as with the backend (`src/client` and `src/api/ekyc.ts`), so connecting the real API needs no page changes: run `bun run dev` instead.

- The camera is real; the uploads land in the mock. Customer: sign up, or log in as `khach@example.com` (an existing account). Staff: open `/login?app=staff` in a second tab and log in as `reviewer@example.com`. Any password of 8+ characters works.
- Both tabs share the same mock data (browser storage), so a decision on the staff side shows up on the customer's page.
- The "Dữ liệu mẫu" button (bottom left) switches app, sets the next application's outcome, moves transactions forward 1/6/24 hours, plants random money-laundering accounts and resets the data.
- All people, cards and numbers are synthetic; seeded card images carry the MẪU / SPECIMEN – SYNTHETIC watermark.

## Code Structure

The frontend code is structured as follows:

- `frontend/src` - The main frontend code.
- `frontend/public` - Static assets.
- `frontend/src/client` - The generated OpenAPI client.
- `frontend/src/components` - The components of the frontend, including the shadcn/ui components in `frontend/src/components/ui`.
- `frontend/src/hooks` - Custom hooks.
- `frontend/src/lib` - Shared frontend utilities.
- `frontend/src/routes` - The frontend routes and pages.

## End-to-End Testing with Playwright

The frontend includes initial end-to-end tests using Playwright. To run the tests, you need to have the Docker Compose stack running. Start the stack with the following command:

```bash
docker compose run --rm backend bash scripts/prestart.sh
docker compose up -d --wait backend
```

Then, you can run the tests with the following command:

```bash
bunx playwright test
```

You can also run your tests in UI mode to see the browser and interact with it running:

```bash
bunx playwright test --ui
```

To stop and remove the Docker Compose stack and clean the data created in tests, use the following command:

```bash
docker compose down -v
```

To update the tests, navigate to the tests directory and modify the existing test files or add new ones as needed.

For more information on writing and running Playwright tests, refer to the official [Playwright documentation](https://playwright.dev/docs/intro).
