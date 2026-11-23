const express = require('express');

const router = express.Router();
router.get('/teams', (req, res) => res.json([]));

module.exports = router;
