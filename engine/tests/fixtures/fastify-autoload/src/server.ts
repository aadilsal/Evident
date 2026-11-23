import Fastify from 'fastify';
import fp from 'fastify-plugin';
import app from './app.js';

const server = Fastify();
server.register(fp(app));
