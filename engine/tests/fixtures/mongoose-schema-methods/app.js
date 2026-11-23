const app = require('express')();
const Post = require('./post');

app.get('/posts', function list(req, res) {
  res.json(Post.recent());
});

app.post('/posts', function create(req, res) {
  const post = new Post(req.body);
  post.store();
  post.shout();
});

app.delete('/posts', function wipe(req, res) {
  Post.wipe();
});
