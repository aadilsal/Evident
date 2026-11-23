const { userService } = require('../services');

const list = async (req, res) => res.json(await userService.all());
const create = async (req, res) => res.json(await userService.add(req.body));

module.exports = { list, create };
