// Intentional injection examples (JavaScript).
const { exec } = require("child_process");

function search(db, term) {
  return db.query(`SELECT * FROM items WHERE name = '${term}'`);
}

function convert(file) {
  exec("convert " + file + " out.png");
}

function safeSearch(db, term) {
  return db.query("SELECT * FROM items WHERE name = $1", [term]);
}
