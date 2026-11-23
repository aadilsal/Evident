const express = require('express');

const router = express.Router();
router.get('/computed', (req, res) => res.json([]));

module.exports = router;
