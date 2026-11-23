const { Router } = require('express');

const api = Router()
  .get('/a', (req, res) => res.json([]))
  .post('/b', (req, res) => res.json([]));

const chained = Router().use('/chained', api);

module.exports = { chained };
