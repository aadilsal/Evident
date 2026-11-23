const { User } = require('../models');

const all = () => User.find();
const add = (body) => User.create(body);

module.exports = { all, add };
