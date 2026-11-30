const { exec } = require("child_process");

function convert(req, res) {
  const name = req.query.name;
  exec(`convert ${name} out.png`);
  res.send("ok");
}

function convertSafe(req, res) {
  const id = parseInt(req.query.id, 10);
  exec(`convert ${id}.png out.png`);
}
