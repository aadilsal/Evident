const express = require('express');
const config = require('./config');
const requireAuth = require('./auth');
const listed = require('./listed');
const admin = require('./admin');
const computed = require('./computed');
const { chained } = require('./chained');

const app = express();
app.use(`${config.api.root}/listed`, listed);
app.use(chained);
app.use(process.env.ADMIN_PATH || '/admin', requireAuth, admin);
app.use(config.basePath, computed);
require('./late')(app);

module.exports = app;
