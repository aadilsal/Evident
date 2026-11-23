const app = require('express')();
const { userController } = require('./controllers');

app.get('/users', userController.list);
app.post('/users', userController.create);
