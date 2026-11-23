const router = require('express').Router();
const users = require('./users');
const docs = require('./docs');
const teams = require('./teams');

const defaultRoutes = [
  // every environment
  { path: '/users', route: users },
];

defaultRoutes.forEach((route) => {
  router.use(route.path, route.route);
});

for (const [path, child] of Object.entries({ '/teams': teams })) {
  router.use(path, child);
}

if (process.env.NODE_ENV === 'development') {
  [{ path: '/docs', route: docs }].forEach(({ path, route }) => router.use(path, route));
}

module.exports = router;
