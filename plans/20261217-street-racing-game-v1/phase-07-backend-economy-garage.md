# Phase 07 — Backend: Accounts, Economy, Garage

Context: [architecture §10–11, §15](../../docs/system-architecture.md)

## Requirements
- Better Auth sign-up/in (email + one OAuth provider), cookie sessions.
- Catalog served from `packages/shared` (bikes, components, prices, weapons), versioned.
- Buy bike, upgrade component (level ≤ 3, enforced in code and DB `CHECK`), select bike.
- `POST /races` computes payout server-side from position/knockdowns with plausibility checks and caps.
- All cash changes recorded in `wallet_ledger`, applied in a transaction.
- Guest play allowed; progress saved only when signed in (prompt after first race).

## Files
- `apps/api/src/{server.ts, auth.ts, db/schema.ts, db/migrations/*, routes/{me,catalog,garage,races}.ts, services/{economy.ts, payout.ts}}`
- `apps/client/src/api/client.ts`

## Steps
1. Postgres + Drizzle schema and migrations (profiles, owned_bikes, bike_components, race_results, wallet_ledger).
2. Auth integration, `/me`.
3. Garage routes with transactional purchase/upgrade.
4. Payout service with min race time per track, knockdown cap, per-race cap, rate limit.
5. Client API wrapper; starting cash + starter bike on profile creation.

## Validation
- Integration tests (test DB): cannot upgrade to level 4; cannot buy with insufficient cash; concurrent double-buy charges once; implausible race time rejected.

## Risks
- Client-side single-player results are forgeable — accepted for v1 with caps; fully fixed by server-authoritative races in phase 10.
