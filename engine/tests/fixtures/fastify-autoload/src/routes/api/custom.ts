export const autoPrefix = '/custom';

export default async function (fastify) {
  fastify.get('/x', async () => []);
}
