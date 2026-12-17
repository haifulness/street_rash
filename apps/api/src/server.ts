import Fastify, { type FastifyInstance, type FastifyServerOptions } from 'fastify';

/** Build the API app without listening, so tests can call it with `inject`. */
export function buildServer(options: FastifyServerOptions = {}): FastifyInstance {
  const app = Fastify(options);

  app.get('/health', async () => ({ status: 'ok' as const }));

  return app;
}
