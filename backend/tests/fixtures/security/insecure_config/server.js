const express = require("express");
const cors = require("cors");
const https = require("https");

const app = express();
app.use(cors());
const agent = new https.Agent({ rejectUnauthorized: false });
app.use(cors({ origin: "https://shop.example.com" }));
