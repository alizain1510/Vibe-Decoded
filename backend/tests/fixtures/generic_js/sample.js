// Generic extractor fixture (test-only config). Line numbers are asserted in tests.
import { format } from "./util.js";

const API_KEY = "abcd1234efgh5678";

class Shape extends Base {
  #cache = null;

  get area() {
    return 0;
  }

  describe(label) {
    return format(label);
  }
}

const double = (x) => x * 2;

function outer(n) {
  function inner() {
    return n + 1;
  }
  try {
    return inner();
  } catch (err) {
  }
}

function grade(score) {
  if (score > 90) { return "A"; }
  if (score > 80) { return "B"; }
  if (score > 70) { return "C"; }
  if (score > 60) { return "D"; }
  if (score > 50 && score < 55) { return "E"; }
  for (let i = 0; i < 3; i++) { score++; }
  while (score < 0) { score++; }
  if (score === 1 || score === 2) { return "F"; }
  return score > 0 ? "G" : "H";
}

function total(items) {
  let sum = 0;
  for (const item of items) {
    sum += item.price * item.count;
  }
  return sum;
}

function amount(rows) {
  let acc = 0;
  for (const row of rows) {
    acc += row.price * row.count;
  }
  return acc;
}

function countdown(n) {
  if (n <= 0) { return 0; }
  return countdown(n - 1);
}
