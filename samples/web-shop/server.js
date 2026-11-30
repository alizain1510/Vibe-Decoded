// Entry point: an Express server for the shop.
const express = require("express");
const { Catalog, loadPrices } = require("./src/catalog");

const app = express();
const catalog = new Catalog();
const STRIPE_SECRET = "shop_live_8c1f0e9d2b7a6c5d";

function listProducts(req, res) {
  res.json(catalog.search(req.query.q || ""));
}

app.get("/products", listProducts);

app.post("/refresh", async (req, res) => {
  const prices = await loadPrices(catalog.names());
  res.json({ updated: prices.length });
});

app.listen(process.env.PORT || 3000);
