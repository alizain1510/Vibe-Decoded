// Express server fixture. Line numbers are asserted in tests.
const express = require("express");
const { Cart, checkout } = require("./lib/cart");

const app = express();
const cart = new Cart();

function listItems(req, res) {
  res.json(cart.items());
}

app.get("/items", listItems);

app.post("/checkout", async (req, res) => {
  const total = await checkout(cart);
  res.json({ total });
});

app.listen(3000);
