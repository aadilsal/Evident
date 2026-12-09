const express = require("express");
const app = express();
const router = express.Router();

app.get("/health", (req, res) => res.send("ok"));
router.get("/items", (req, res) => res.json([]));

function mount(prefix) {
  app.use(prefix, router);
}
mount(process.argv[2]);

const handler = require(process.env.HANDLER_PATH);
module.exports = { app, handler };
