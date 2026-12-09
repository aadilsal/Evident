const AuthController = require('./controller').getInstance();

module.exports = {
  user: AuthController.user,
};
