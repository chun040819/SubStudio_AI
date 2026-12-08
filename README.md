# SubStudio AI

Local AI subtitle studio. Specs live in [`docs/`](docs/); vocabulary in [`GLOSSARY.md`](GLOSSARY.md).

## Setup (macOS)

Requires [uv](https://docs.astral.sh/uv/), Node.js, and ffmpeg with libass:

```bash
brew install ffmpeg-full
cp .env.example .env   # then set API_KEY
```

## Run

```bash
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
