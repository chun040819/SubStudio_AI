---
status: accepted
---

# Run the app as one Docker image

SubStudio runs as a single container (`compose.yaml` → `Dockerfile` target `app`): FastAPI on port 8000 serves both `/api` and the built frontend, with Debian's ffmpeg 7 (built with libass) and the bundled Noto fonts inside the image. Project data lives in `./data` on the host, mounted at `/data`; the API key comes from `.env`. Chosen so the app runs on any machine with Docker, instead of each one needing Homebrew `ffmpeg-full`, uv, and Node.

## Consequences

- Burn-in uses the container's ffmpeg (7.x), not the Mac's (9.x). Tests run against both: `docker compose --profile test run --rm --build test` and local `uv run pytest`.
- The test image uses `espeak-ng` where macOS uses `say` to synthesise speech fixtures.
- ffmpeg 7's mp3 duration estimate overshoots decoded audio by ~0.1 s, so a pause that ends within 0.25 s of the end counts as running to the end.
- Local dev (uv + Vite with hot reload) still works unchanged; the frontend is only served by FastAPI when `frontend/dist` exists.

## Considered Options

- **Separate frontend (nginx) and backend containers**: closer to a production deploy, but two images and a proxy config for a single-user local tool.
- **Dev container with bind mounts and hot reload**: better for editing on other machines, but heavier; can be added later as a compose override.
