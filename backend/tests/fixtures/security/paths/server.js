const fs = require("fs");
const path = require("path");

function download(req, res) {
  res.sendFile(path.join(__dirname, "files", req.params.name));
}

function readNote(req, res) {
  const file = req.query.file;
  fs.readFile(file, (err, data) => res.send(data));
}

function safe(req, res) {
  res.sendFile(path.basename(req.params.name), { root: "files" });
}
