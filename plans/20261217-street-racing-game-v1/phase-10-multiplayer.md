# Phase 10 — Online Multiplayer (future)

Context: [architecture §12](../../docs/system-architecture.md)

## Requirements
- Rooms of up to 8; empty seats filled by bots.
- Server-authoritative: Node game server runs `packages/sim` with `@dimforge/rapier3d-deterministic` at 60 Hz.
- All bikes use `SPEC_STATS`; owned bikes only change cosmetics.
- Client prediction + reconciliation for own bike; interpolation (~100 ms) for others.
- Lag-compensated weapon hits; server results drive payout (trusted).
- Matchmaking via API; reconnect within 10 s keeps the seat (bot takes over meanwhile).

## Files
- `apps/game-server/src/{room.ts, net/protocol.ts, net/snapshot.ts, lag-comp.ts}`
- `apps/client/src/net/{connection.ts, prediction.ts, interpolation.ts}`
- `apps/api/src/routes/matchmaking.ts`

## Steps
1. Swap to deterministic Rapier build in both client and server; verify cross-browser determinism with replay tests.
2. Binary protocol (inputs up, delta snapshots down at 20–30 Hz).
3. Prediction/reconciliation for own bike; interpolation for others.
4. Lag compensation for swings.
5. Matchmaking, room lifecycle, reconnect.
6. Load test: 50 concurrent rooms per server instance.

## Risks
- Physics prediction mispredictions on collisions between bikes — smooth corrections over several frames.
- Server cost scales with rooms — measure CPU per room before choosing hosting.
