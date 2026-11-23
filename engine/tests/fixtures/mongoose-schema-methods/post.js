const mongoose = require('mongoose');

const PostSchema = new mongoose.Schema({ title: String });

PostSchema.methods = {
  store: function () {
    return this.save();
  },
};

PostSchema.statics.recent = function () {
  return this.find().limit(5);
};

PostSchema.static('wipe', function () {
  return this.deleteMany({});
});

PostSchema.methods.shout = function () {
  return this.title.toUpperCase();
};

module.exports = mongoose.model('Post', PostSchema);
