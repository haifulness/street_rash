# Street Rash (working title)

Browser motorbike street-racing game. See [docs/system-architecture.md](docs/system-architecture.md) and the [v1 plan](plans/20261217-street-racing-game-v1/plan.md).

## Setup

Requires Node 22+ and pnpm 10.

```bash
pnpm install
pnpm dev          # game client at http://localhost:5173
pnpm dev:api      # API at http://127.0.0.1:3001
```

## Checks

```bash
pnpm typecheck && pnpm lint && pnpm test && pnpm build
```

## Layout

- `apps/client` — Three.js renderer, keyboard input, UI
- `apps/api` — Fastify API
- `packages/sim` — headless, deterministic game simulation (Rapier); must not import rendering or browser APIs
- `packages/shared` — types and constants shared by all of the above
