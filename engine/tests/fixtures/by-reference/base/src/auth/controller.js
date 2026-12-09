class AuthController {
  user(req, res) {
    return res.json(req.user);
  }

  static getInstance() {
    if (!this.instance) {
      this.instance = new this();
    }
    return this.instance;
  }
}

module.exports = AuthController;
