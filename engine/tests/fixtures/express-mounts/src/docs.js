const express = require('express');

const router = express.Router();
router.get('/docs', (req, res) => res.json([]));

module.exports = router;
