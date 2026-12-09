const express = require('express');
const auth = require('./auth');
const handlers = require('./handlers');

const app = express();

app.get('/user', auth.user);
app.get('/items', handlers.list);

module.exports = app;
