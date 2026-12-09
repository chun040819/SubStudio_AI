# SubStudio AI

Local AI subtitle studio. Specs live in [`docs/`](docs/); vocabulary in [`GLOSSARY.md`](GLOSSARY.md).

## Run (Docker)

Requires [Docker](https://docs.docker.com/get-docker/) with Compose. Nothing else needs installing.

```bash
cp .env.example .env   # then set API_KEY
docker compose up -d --build
```

Open <http://localhost:8000>. Projects are stored in `./data`. Stop with `docker compose down`.

Run the tests in the container:

```bash
docker compose --profile test run --rm --build test
```

## Local development (macOS, optional)

For hot reload. Requires [uv](https://docs.astral.sh/uv/), Node.js, and ffmpeg with libass:

```bash
brew install ffmpeg-full
cp .env.example .env   # then set API_KEY

# terminal 1
cd backend && uv run uvicorn app.main:app --reload

# terminal 2
cd frontend && npm install && npm run dev
```

Open <http://localhost:5173>.

## Check

```bash
cd backend && uv run pytest && uv run pyright
cd frontend && npm run build && npm run lint
```

Bundled fonts: Noto Sans TC and Noto Serif TC ([SIL Open Font License](backend/fonts/OFL.txt)).
