import { afterAll, describe, expect, it } from 'vitest';
import { buildServer } from '../src/server';

const app = buildServer();
afterAll(() => app.close());

describe('GET /health', () => {
  it('reports the API is up', async () => {
    const res = await app.inject({ method: 'GET', url: '/health' });
    expect(res.statusCode).toBe(200);
    expect(res.json()).toEqual({ status: 'ok' });
  });

  it('returns 404 for unknown routes', async () => {
    const res = await app.inject({ method: 'GET', url: '/nope' });
    expect(res.statusCode).toBe(404);
  });
});
