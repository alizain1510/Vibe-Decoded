function load(res) {
  try {
    return JSON.parse(res);
  } catch (err) {}
}

function handler(req, res, err) {
  res.status(500).send(err.stack);
}
