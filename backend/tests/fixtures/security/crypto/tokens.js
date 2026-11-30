const crypto = require("crypto");

function makeSessionToken() {
  return Math.random().toString(36).slice(2);
}

function safeToken() {
  return crypto.randomBytes(32).toString("hex");
}
