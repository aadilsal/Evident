export default async function (fastify) {
  fastify.withTypeProvider().get('/:id', async () => ({}));
  fastify.post('/', async () => ({}));
}
