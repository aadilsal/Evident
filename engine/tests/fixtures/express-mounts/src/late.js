const requireAuth = require('./auth');

module.exports = (app) => {
  app.get('/late/open', (req, res) => res.json([]));
  app.use('/late', requireAuth);
  app.get('/late/one', (req, res) => res.json([]));
};
